"""Discover HTML form fields from a page (site-adapter discovery)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from shared.result import looks_blocked

SKIP_INPUT_TYPES = {
    "hidden",
    "submit",
    "button",
    "image",
    "reset",
    "file",
}
HONEYPOT_HINTS = ("honeypot", "hp_", "website_url", "fax_only", "leave_blank")
# Chrome chrome / locale widgets — not crawl form fields (DoorDash "Select Language").
SKIP_FIELD_HINTS = (
    "select language",
    "choose language",
    "language selector",
    "cookie settings",
    "sign in",
    "log in",
    "search google",
)


@dataclass
class DiscoveredField:
    key: str
    name: str
    label: str
    field_type: str  # text, email, select, checkbox, radio, textarea, number, ...
    required: bool = False
    placeholder: str = ""
    options: list[dict[str, str]] = field(default_factory=list)  # [{value,label}]
    css: str = ""
    tag: str = "input"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiscoveredForm:
    index: int
    name: str
    action: str
    method: str
    fields: list[DiscoveredField] = field(default_factory=list)
    submit_text: str = "Submit"
    form_css: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "action": self.action,
            "method": self.method,
            "submit_text": self.submit_text,
            "form_css": self.form_css,
            "fields": [f.to_dict() for f in self.fields],
        }


def _slug(text: str, fallback: str) -> str:
    raw = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return (raw[:48] or fallback)[:48]


def _label_for(el: Tag, soup: BeautifulSoup) -> str:
    el_id = (el.get("id") or "").strip()
    if el_id:
        lab = soup.find("label", attrs={"for": el_id})
        if lab:
            return " ".join(lab.get_text(" ", strip=True).split())
    parent_lab = el.find_parent("label")
    if parent_lab:
        return " ".join(parent_lab.get_text(" ", strip=True).split())
    aria = (el.get("aria-label") or "").strip()
    if aria:
        return aria
    title = (el.get("title") or "").strip()
    if title:
        return title
    placeholder = (el.get("placeholder") or "").strip()
    if placeholder:
        return placeholder
    name = (el.get("name") or el.get("id") or "").strip()
    return name.replace("_", " ").replace("-", " ").title() or "Field"


def _is_required(el: Tag) -> bool:
    if el.has_attr("required") or el.get("aria-required") in ("true", "1"):
        return True
    classes = " ".join(el.get("class") or []).lower()
    return "required" in classes or "mandatory" in classes


def _is_honeypot(el: Tag, label: str) -> bool:
    blob = " ".join(
        [
            (el.get("name") or ""),
            (el.get("id") or ""),
            (el.get("class") and " ".join(el.get("class")) or ""),
            label,
        ]
    ).lower()
    if any(h in blob for h in HONEYPOT_HINTS):
        return True
    style = (el.get("style") or "").lower()
    if "display:none" in style.replace(" ", "") or "visibility:hidden" in style.replace(" ", ""):
        return True
    return False


def _css_for(el: Tag) -> str:
    el_id = (el.get("id") or "").strip()
    if el_id:
        return f"#{el_id}"
    name = (el.get("name") or "").strip()
    tag = el.name or "input"
    if name:
        return f'{tag}[name="{name}"]'
    return tag


def discover_forms_from_html(html: str, *, page_url: str = "") -> list[DiscoveredForm]:
    """Parse forms and user-facing fields from HTML."""
    soup = BeautifulSoup(html or "", "lxml")
    forms: list[DiscoveredForm] = []
    form_tags = soup.find_all("form")
    if not form_tags:
        # Fallback: orphan inputs in main content (SPA shells often have no <form>)
        orphans = _fields_from_container(soup, soup)
        if orphans:
            forms.append(
                DiscoveredForm(
                    index=0,
                    name="Page inputs (no <form> tag)",
                    action=page_url or "",
                    method="get",
                    fields=orphans,
                    submit_text="Submit",
                    form_css="body",
                )
            )
        return forms

    for idx, form in enumerate(form_tags):
        action = (form.get("action") or "").strip()
        if action and page_url:
            action = urljoin(page_url, action)
        method = (form.get("method") or "get").strip().lower() or "get"
        form_id = (form.get("id") or "").strip()
        form_name = (form.get("name") or form_id or f"Form {idx + 1}").strip()
        form_css = f"#{form_id}" if form_id else f"form:nth-of-type({idx + 1})"

        submit = form.find(["button", "input"], attrs={"type": "submit"}) or form.find(
            "button"
        )
        submit_text = "Submit"
        if submit:
            submit_text = (
                submit.get_text(" ", strip=True)
                or submit.get("value")
                or submit.get("aria-label")
                or "Submit"
            )

        fields = _fields_from_container(soup, form)
        if not fields:
            continue
        forms.append(
            DiscoveredForm(
                index=idx,
                name=form_name,
                action=action or page_url or "",
                method=method,
                fields=fields,
                submit_text=submit_text[:80],
                form_css=form_css,
            )
        )
    if not forms:
        orphans = _fields_from_container(soup, soup)
        if orphans:
            forms.append(
                DiscoveredForm(
                    index=0,
                    name="Page inputs (no usable <form>)",
                    action=page_url or "",
                    method="get",
                    fields=orphans,
                    submit_text="Submit",
                    form_css="body",
                )
            )
    return forms


def _fields_from_container(soup: BeautifulSoup, root: Tag) -> list[DiscoveredField]:
    fields: list[DiscoveredField] = []
    seen: set[str] = set()

    controls = root.find_all(["input", "select", "textarea"])
    for el in controls:
        tag = el.name or "input"
        itype = (el.get("type") or ("select" if tag == "select" else "text")).lower()
        if tag == "input" and itype in SKIP_INPUT_TYPES:
            continue
        name = (el.get("name") or el.get("id") or "").strip()
        if not name:
            name = (el.get("placeholder") or el.get("aria-label") or "").strip()
        if not name:
            continue
        label = _label_for(el, soup)
        if _is_honeypot(el, label):
            continue
        blob = " ".join(
            [
                label,
                name,
                (el.get("id") or ""),
                (el.get("placeholder") or ""),
                (el.get("aria-label") or ""),
            ]
        ).lower()
        if any(h in blob for h in SKIP_FIELD_HINTS):
            continue
        key = _slug(name, f"field_{len(fields)}")
        if key in seen:
            key = f"{key}_{len(fields)}"
        seen.add(key)

        options: list[dict[str, str]] = []
        field_type = itype
        if tag == "select":
            field_type = "select"
            for opt in el.find_all("option"):
                val = opt.get("value")
                if val is None:
                    val = opt.get_text(strip=True)
                text = opt.get_text(" ", strip=True) or str(val)
                options.append({"value": str(val), "label": text})
        elif tag == "textarea":
            field_type = "textarea"

        fields.append(
            DiscoveredField(
                key=key,
                name=name,
                label=label or name,
                field_type=field_type,
                required=_is_required(el),
                placeholder=(el.get("placeholder") or "")[:120],
                options=options,
                css=_css_for(el),
                tag=tag,
            )
        )
    return fields


def _merge_live_forms(
    forms: list[DiscoveredForm],
    live_fields: list[dict[str, Any]],
    *,
    page_url: str,
) -> list[DiscoveredForm]:
    """Prefer live-DOM fields (shadow roots / no name=) when static HTML missed them."""
    if not live_fields:
        return forms
    existing = {
        (f.css or f.name or f.key)
        for form in forms
        for f in form.fields
    }
    extras: list[DiscoveredField] = []
    for raw in live_fields:
        css = str(raw.get("css") or "")
        name = str(raw.get("name") or raw.get("key") or "")
        if (css or name) in existing:
            continue
        extras.append(
            DiscoveredField(
                key=_slug(str(raw.get("key") or name), f"live_{len(extras)}"),
                name=name or f"live_{len(extras)}",
                label=str(raw.get("label") or name or "Field"),
                field_type=str(raw.get("field_type") or "text"),
                required=bool(raw.get("required")),
                placeholder=str(raw.get("placeholder") or "")[:120],
                options=list(raw.get("options") or []),
                css=css,
                tag=str(raw.get("tag") or "input"),
            )
        )
        existing.add(css or name)
    if not extras:
        return forms
    if forms:
        forms[0].fields.extend(extras)
        return forms
    return [
        DiscoveredForm(
            index=0,
            name="Live page fields",
            action=page_url or "",
            method="get",
            fields=extras,
            submit_text="Submit",
            form_css="body",
        )
    ]


def discover_forms_auto(
    url: str,
    *,
    user_data_dir: str,
    prefer: str = "edge",
    timeout_seconds: int = 180,
    settle_ms: int = 3_000,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    One-shot discovery: open verification browser, wait until Cloudflare
    clears (or cookies already work), then parse forms.

    Returns (launch_info, discovery_payload).
    """
    from shared.chrome_cdp import launch_and_wait_for_discovery

    launched, page = launch_and_wait_for_discovery(
        url,
        user_data_dir=user_data_dir,
        prefer=prefer,
        timeout_seconds=timeout_seconds,
    )
    html = page.get("html") or ""
    page_url = page.get("url") or url
    status = int(page.get("status_code") or 0)
    error = page.get("error")
    if not launched.get("ok"):
        error = launched.get("message") or error
        html = ""
    elif not page.get("verified"):
        error = (
            "Timed out waiting for Cloudflare / DoorDash to finish. "
            "If a Verify checkbox appeared, click it in the opened window "
            "and run Discover again (the session is reused)."
        )
        if looks_blocked(status or 200, html) or len(html) < 500:
            html = ""

    _ = settle_ms
    forms = _merge_live_forms(
        discover_forms_from_html(html, page_url=page_url) if html else [],
        page.get("live_fields") or [],
        page_url=page_url,
    )
    payload = {
        "url": page_url,
        "seed_url": url,
        "host": urlparse(page_url).netloc or urlparse(url).netloc,
        "status_code": status,
        "engine": page.get("engine") or "cdp",
        "error": error,
        "html_length": len(html or ""),
        "form_count": len(forms),
        "forms": [f.to_dict() for f in forms],
        "cookies": page.get("cookies") or {},
        "verified": bool(page.get("verified")),
    }
    return launched, payload


def discover_forms_via_cdp(
    url: str,
    *,
    port: int = 9222,
    settle_ms: int = 3_000,
    navigate: bool = False,
) -> dict[str, Any]:
    """Attach to Chrome opened for verification and discover forms from live HTML."""
    from shared.chrome_cdp import fetch_html_via_cdp

    try:
        data = fetch_html_via_cdp(
            url, port=port, settle_ms=settle_ms, navigate=navigate
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "url": url,
            "seed_url": url,
            "host": urlparse(url).netloc,
            "status_code": 0,
            "engine": f"cdp:{port}",
            "error": str(exc),
            "html_length": 0,
            "form_count": 0,
            "forms": [],
        }

    html = data.get("html") or ""
    page_url = data.get("url") or url
    status = int(data.get("status_code") or 0)
    error = None
    live_fields: list[dict[str, Any]] = list(data.get("live_fields") or [])
    if looks_blocked(status or 200, html) or len(html) < 500:
        error = (
            "Page still looks like a Cloudflare challenge. "
            "Finish **Verify you are human** in Chrome until DoorDash fully loads, "
            "then click Continue again."
        )
        html = ""

    forms = _merge_live_forms(
        discover_forms_from_html(html, page_url=page_url) if html else [],
        live_fields,
        page_url=page_url,
    )
    return {
        "url": page_url,
        "seed_url": url,
        "host": urlparse(page_url).netloc or urlparse(url).netloc,
        "status_code": status,
        "engine": data.get("engine") or f"cdp:{port}",
        "error": error,
        "html_length": len(html or ""),
        "form_count": len(forms),
        "forms": [f.to_dict() for f in forms],
        "cookies": data.get("cookies") or {},
    }


def discover_forms_via_fetch(
    url: str,
    *,
    html: str | None = None,
    use_playwright: bool = True,
    headed: bool = False,
    timeout_ms: int = 60_000,
    settle_ms: int = 5_000,
    wait_human_seconds: int = 0,
    browser_profile: str | None = None,
) -> dict[str, Any]:
    """
    GET the page (Playwright preferred for JS forms) and return discovery payload.
    """
    page_url = url
    fetched_html = html or ""
    engine = "provided"
    error = None
    status = 200

    if not fetched_html:
        if use_playwright:
            try:
                from engines.playwright_engine.scraper import PlaywrightConfig, PlaywrightEngine

                result = PlaywrightEngine(
                    PlaywrightConfig(
                        headless=not headed,
                        timeout_ms=timeout_ms,
                        settle_ms=settle_ms,
                        wait_human_seconds=int(wait_human_seconds or 0),
                        user_data_dir=browser_profile or None,
                    )
                ).get(url)
                fetched_html = result.html or ""
                page_url = result.url or url
                status = result.status_code
                engine = result.engine
                error = result.error
                # Challenge / empty pages must not be treated as successful form HTML.
                if result.blocked:
                    error = error or "Cloudflare challenge/block detected or empty page"
                    if looks_blocked(status, fetched_html) or len(fetched_html) < 500:
                        fetched_html = ""
            except Exception as exc:  # noqa: BLE001
                error = str(exc)

        if not fetched_html:
            try:
                import requests

                resp = requests.get(
                    url,
                    timeout=30,
                    headers={"User-Agent": "WebHarvestingApp/1.0"},
                )
                fetched_html = resp.text or ""
                status = resp.status_code
                engine = "requests"
                page_url = str(resp.url)
            except Exception as exc:  # noqa: BLE001
                error = error or str(exc)

    forms = discover_forms_from_html(fetched_html, page_url=page_url)
    host = urlparse(page_url).netloc or urlparse(url).netloc
    return {
        "url": page_url,
        "seed_url": url,
        "host": host,
        "status_code": status,
        "engine": engine,
        "error": error,
        "html_length": len(fetched_html or ""),
        "form_count": len(forms),
        "forms": [f.to_dict() for f in forms],
    }
