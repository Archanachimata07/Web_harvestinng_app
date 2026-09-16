"""
Auto-fill live page fields from a small set of defaults (set once, reused).

DoorDash-style UIs often have no <form> and no name= — we match by placeholder,
aria-label, id, and role=combobox. Values persist per host in output/.autofill.json.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

AUTOFILL_PATH = Path("output") / ".autofill.json"

# DoorDash / similar: wait for these before discovering or filling.
ADDRESS_SELECTORS = (
    "#HomeAddressAutocomplete",
    "input[placeholder*='delivery address' i]",
    "input[placeholder*='Enter delivery' i]",
    "input[aria-label*='delivery address' i]",
    "input[aria-label*='address' i]",
    "[role='combobox']",
    "input[autocomplete='street-address']",
    "input[autocomplete='address-line1']",
)


def wait_for_page_ready(page, timeout_ms: int = 12_000) -> bool:
    """Wait for any interactive content — not a specific address widget."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 8_000))
    except Exception:  # noqa: BLE001
        pass
    for sel in ("a[href]", "input", "select", "textarea", "[role='combobox']", "main", "body"):
        try:
            page.locator(sel).first.wait_for(state="attached", timeout=min(timeout_ms, 3_000))
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


def wait_for_address_field(page, timeout_ms: int = 25_000) -> bool:
    """Optional: wait for a delivery/address control if this page has one."""
    budget = min(int(timeout_ms), 6_000)
    for sel in ADDRESS_SELECTORS:
        try:
            page.locator(sel).first.wait_for(state="visible", timeout=budget)
            return True
        except Exception:  # noqa: BLE001
            budget = min(budget, 1_500)
            continue
    return False


def locator_fallback_fields(page) -> list[dict[str, Any]]:
    """If JS extract fails, build fields from known Playwright locators."""
    out: list[dict[str, Any]] = []
    for sel in ADDRESS_SELECTORS:
        try:
            loc = page.locator(sel).first
            if loc.count() == 0:
                continue
            if not loc.is_visible():
                continue
            ph = ""
            try:
                ph = loc.get_attribute("placeholder") or loc.get_attribute("aria-label") or ""
            except Exception:  # noqa: BLE001
                ph = "Enter delivery address"
            out.append(
                {
                    "key": "HomeAddressAutocomplete",
                    "name": "HomeAddressAutocomplete",
                    "label": ph or "Enter delivery address",
                    "field_type": "text",
                    "required": True,
                    "placeholder": ph,
                    "options": [],
                    "css": sel,
                    "tag": "input",
                    "role": "combobox",
                }
            )
            break
        except Exception:  # noqa: BLE001
            continue
    return out

EXTRACT_FIELDS_JS = r"""
() => {
  const skipType = new Set(["hidden","submit","button","image","reset","file","password"]);
  const skipHint = /select language|choose language|cookie|sign in|log in|password|promo/i;
  const seen = new Set();
  const out = [];

  function walk(root, shadowPath) {
    const nodes = root.querySelectorAll(
      "input, select, textarea, [role='combobox'], [contenteditable='true']"
    );
    for (const el of nodes) {
      const tag = (el.tagName || "").toLowerCase();
      const type = (el.getAttribute("type") || (tag === "select" ? "select" : "text")).toLowerCase();
      if (tag === "input" && skipType.has(type)) continue;
      const id = el.id || "";
      const name = el.getAttribute("name") || "";
      const ph = el.getAttribute("placeholder") || "";
      const aria = el.getAttribute("aria-label") || "";
      const title = el.getAttribute("title") || "";
      const esc = (s) => String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"');
      const labelFor = id ? (document.querySelector('label[for="' + esc(id) + '"]') || {}) : {};
      const labelText = (labelFor.textContent || "").trim();
      const blob = [labelText, name, id, ph, aria, title].join(" ");
      if (skipHint.test(blob)) continue;
      if (!id && !name && !ph && !aria && tag !== "select") continue;
      const key = id || name || ph || aria || `${tag}_${out.length}`;
      if (seen.has(key)) continue;
      seen.add(key);
      let css = id ? ("#" + id.replace(/([^\w-])/g, "\\$1")) : (name ? `${tag}[name="${esc(name)}"]` : "");
      if (!css && ph) css = `${tag}[placeholder="${ph.replace(/"/g, '\\"')}"]`;
      if (!css && aria) css = `[aria-label="${aria.replace(/"/g, '\\"')}"]`;
      const role = (el.getAttribute("role") || "").toLowerCase();
      let fieldType = type;
      if (tag === "select") fieldType = "select";
      else if (tag === "textarea") fieldType = "textarea";
      else if (role === "combobox" || /address|location|city|search/i.test(blob)) fieldType = "text";
      const options = [];
      if (tag === "select") {
        for (const opt of el.querySelectorAll("option")) {
          options.push({value: opt.value, label: (opt.textContent || "").trim()});
        }
      }
      out.push({
        key: key.slice(0, 48),
        name: name || id || key,
        label: labelText || aria || ph || name || id,
        field_type: fieldType,
        required: !!(el.required || el.getAttribute("aria-required") === "true"),
        placeholder: ph.slice(0, 120),
        options,
        css,
        tag: tag || "input",
        role,
      });
    }
    const all = root.querySelectorAll("*");
    for (const el of all) {
      if (el.shadowRoot) walk(el.shadowRoot, true);
    }
  }
  walk(document, false);
  return out;
}
"""


@dataclass
class AutofillDefaults:
    address: str = ""
    city: str = ""
    zip_code: str = ""
    email: str = ""
    search: str = ""
    submit: bool = True

    def any(self) -> bool:
        return any(
            [
                self.address.strip(),
                self.city.strip(),
                self.zip_code.strip(),
                self.email.strip(),
                self.search.strip(),
            ]
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> AutofillDefaults:
        data = data or {}
        return cls(
            address=str(data.get("address") or data.get("autofill_address") or "").strip(),
            city=str(data.get("city") or data.get("autofill_city") or "").strip(),
            zip_code=str(
                data.get("zip_code") or data.get("zip") or data.get("autofill_zip") or ""
            ).strip(),
            email=str(data.get("email") or data.get("autofill_email") or "").strip(),
            search=str(data.get("search") or data.get("autofill_search") or "").strip(),
            submit=bool(data.get("submit", True) if data.get("autofill_submit", True) else False),
        )


def load_autofill(host: str = "") -> AutofillDefaults:
    if not AUTOFILL_PATH.exists():
        return AutofillDefaults()
    try:
        raw = json.loads(AUTOFILL_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return AutofillDefaults()
    if host and isinstance(raw.get("hosts"), dict) and raw["hosts"].get(host):
        return AutofillDefaults.from_mapping(raw["hosts"][host])
    if isinstance(raw.get("default"), dict):
        return AutofillDefaults.from_mapping(raw["default"])
    return AutofillDefaults.from_mapping(raw if isinstance(raw, dict) else {})


def save_autofill(defaults: AutofillDefaults, host: str = "") -> None:
    AUTOFILL_PATH.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {"default": defaults.to_dict(), "hosts": {}}
    if AUTOFILL_PATH.exists():
        try:
            data = json.loads(AUTOFILL_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {"default": defaults.to_dict(), "hosts": {}}
        except Exception:  # noqa: BLE001
            data = {"default": defaults.to_dict(), "hosts": {}}
    data.setdefault("hosts", {})
    data["default"] = defaults.to_dict()
    if host:
        data["hosts"][host] = defaults.to_dict()
    AUTOFILL_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def field_role(field: dict[str, Any]) -> str | None:
    blob = " ".join(
        str(field.get(k) or "")
        for k in ("label", "name", "key", "placeholder", "css", "role")
    ).lower()
    # Do not treat generic "location" as an address — that leaked "Sydney" into US gov forms.
    if any(
        x in blob
        for x in (
            "street-address",
            "street address",
            "delivery address",
            "homeaddress",
            "address-line",
            "postal address",
        )
    ):
        return "address"
    if "address" in blob and "email" not in blob and "ip address" not in blob:
        return "address"
    if "zip" in blob or "postal" in blob or "postcode" in blob:
        return "zip_code"
    if "city" in blob or "suburb" in blob:
        return "city"
    if "email" in blob or "e-mail" in blob:
        return "email"
    if any(x in blob for x in ("search", "query", "find", "keyword")):
        return "search"
    return None


def values_for_fields(fields: list[dict[str, Any]], defaults: AutofillDefaults) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in fields:
        role = field_role(field)
        val = ""
        if role == "address":
            val = defaults.address
        elif role == "city":
            val = defaults.city or defaults.address
        elif role == "zip_code":
            val = defaults.zip_code
        elif role == "email":
            val = defaults.email
        elif role == "search":
            val = defaults.search or defaults.address
        if val:
            key = field.get("key") or field.get("name")
            if key:
                out[str(key)] = val
            name = field.get("name")
            if name:
                out[str(name)] = val
    return out


def extract_live_fields(page) -> list[dict[str, Any]]:
    wait_for_page_ready(page, timeout_ms=8_000)
    fields: list[dict[str, Any]] = []
    try:
        raw = page.evaluate(EXTRACT_FIELDS_JS)
        fields = [f for f in (raw or []) if isinstance(f, dict)]
    except Exception:  # noqa: BLE001
        fields = []
    if not fields:
        extra = locator_fallback_fields(page)
        if extra:
            fields = extra + fields
    return fields


def apply_iteration_choice(page, choice: dict[str, Any]) -> dict[str, Any]:
    """Apply one site-derived select/text value, then wait for the page to update."""
    kind = (choice or {}).get("kind") or "text"
    filled: list[str] = []
    errors: list[str] = []
    label = str(choice.get("label") or choice.get("value") or "")
    try:
        css = choice.get("css") or ""
        locator = page.locator(css).first if css else None
        if kind == "select":
            if locator is None or locator.count() == 0:
                name = choice.get("name") or ""
                if name:
                    locator = page.get_by_label(str(name), exact=False)
            if locator is None or locator.count() == 0:
                raise RuntimeError("select not found")
            try:
                locator.select_option(value=str(choice.get("value") or ""))
            except Exception:  # noqa: BLE001
                locator.select_option(label=str(choice.get("label") or choice.get("value") or ""))
            filled.append(label)
        else:
            value = str(choice.get("value") or "")
            if locator is not None and locator.count() > 0:
                from shared.form_fill import _fill_textish

                _fill_textish(page, locator, value, is_address=False)
                filled.append(label)
            else:
                defaults = AutofillDefaults(address=value, city=value, search=value, submit=False)
                return apply_autofill_on_page(page, defaults)
        page.wait_for_timeout(1_200)
        try:
            page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:  # noqa: BLE001
            pass
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))
    return {"filled": filled, "errors": errors, "choice": choice}


def apply_autofill_on_page(page, defaults: AutofillDefaults) -> dict[str, Any]:
    """Fill matching fields on the current page. Returns what was filled."""
    from shared.form_fill import _fill_textish, _submit_form

    fields = extract_live_fields(page)
    values = values_for_fields(fields, defaults)
    filled: list[str] = []
    errors: list[str] = []
    for field in fields:
        key = field.get("key") or field.get("name")
        raw = values.get(key) if key in values else values.get(field.get("name"))
        if not raw:
            continue
        css = field.get("css") or ""
        try:
            locator = page.locator(css).first if css else None
            if locator is None or locator.count() == 0:
                continue
            role = field_role(field)
            _fill_textish(page, locator, str(raw), is_address=(role == "address"))
            filled.append(str(field.get("label") or key))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{field.get('label') or key}: {exc}")

    submitted = False
    if defaults.submit and filled:
        try:
            _submit_form(page, {"submit_text": "Submit"}, 2500)
            submitted = True
        except Exception as exc:  # noqa: BLE001
            errors.append(f"submit: {exc}")

    return {
        "fields_seen": len(fields),
        "fields": fields,
        "filled": filled,
        "submitted": submitted,
        "errors": errors,
        "values_used": {k: v for k, v in values.items() if v},
    }


def host_of(url: str) -> str:
    return urlparse(url).netloc.lower()
