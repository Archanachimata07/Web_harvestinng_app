"""
Fill a bare text box from THE PAGE'S OWN context — not a hardcoded city.

Order:
  1. Placeholder / title examples ("e.g. Los Angeles, CA")
  2. City, ST (or similar) already written on the page or in JSON-LD
  3. Tokens from the site's own URLs/sitemaps
  4. Optional LLM, grounded only in that page excerpt (if an API key is set)
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from shared.auto_fill import field_role

EG_RE = re.compile(
    r"(?:e\.g\.|eg\.|example|ex\.|try)\s*:?\s*[\"']?([^\"'\n|]{2,60})",
    re.I,
)
CITY_ST_RE = re.compile(
    r"\b([A-Z][a-z]+(?:[ -][A-Z][a-z]+){0,3}),\s*([A-Z]{2})\b"
)
ZIP_RE = re.compile(r"\b(\d{5})(?:-\d{4})?\b")
NPI_RE = re.compile(r"\b(\d{10})\b")

SKIP_CITY_WORDS = {
    "United",
    "States",
    "Privacy",
    "Cookie",
    "Terms",
    "Search",
    "Home",
    "About",
    "Contact",
    "Skip",
    "Main",
    "Content",
    "JavaScript",
    "Error",
    "Please",
}


def examples_from_placeholder(text: str) -> list[str]:
    out: list[str] = []
    raw = (text or "").strip()
    if not raw:
        return out
    for m in EG_RE.finditer(raw):
        val = m.group(1).strip(" .,:;")
        if 2 <= len(val) <= 60:
            out.append(val)
    # "City, ST" sitting in the placeholder itself
    for m in CITY_ST_RE.finditer(raw):
        out.append(f"{m.group(1)}, {m.group(2)}")
    return list(dict.fromkeys(out))


def _json_ld_places(soup: BeautifulSoup) -> list[str]:
    import json

    found: list[str] = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(tag.string or "")
        except Exception:  # noqa: BLE001
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
                continue
            if not isinstance(item, dict):
                continue
            addr = item.get("address")
            if isinstance(addr, dict):
                city = (addr.get("addressLocality") or "").strip()
                region = (addr.get("addressRegion") or "").strip()
                if city and region:
                    found.append(f"{city}, {region}")
                elif city:
                    found.append(city)
            for key in ("addressLocality", "addressRegion", "name"):
                val = item.get(key)
                if isinstance(val, str) and 2 < len(val) < 50:
                    found.append(val.strip())
            for v in item.values():
                if isinstance(v, (dict, list)):
                    stack.append(v)
    return list(dict.fromkeys(found))


def _city_st_from_text(text: str, *, limit: int = 20) -> list[str]:
    found: list[str] = []
    for m in CITY_ST_RE.finditer(text or ""):
        city, st = m.group(1), m.group(2)
        if city in SKIP_CITY_WORDS:
            continue
        found.append(f"{city}, {st}")
        if len(found) >= limit:
            break
    return list(dict.fromkeys(found))


def context_values_for_field(
    *,
    html: str,
    page_url: str,
    field: dict[str, Any],
    extra_tokens: list[str] | None = None,
    limit: int = 8,
) -> list[str]:
    """Candidates that already appear in this site's UI / markup / URLs."""
    role = field_role(field)
    blob = " ".join(
        str(field.get(k) or "")
        for k in ("label", "placeholder", "name", "key", "title")
    )
    values = examples_from_placeholder(blob)
    soup = BeautifulSoup(html or "", "lxml")
    visible = soup.get_text(" ", strip=True)[:20_000]

    if role in {"city", "address", None} or "city" in blob.lower() or "location" in blob.lower():
        values.extend(_json_ld_places(soup))
        values.extend(_city_st_from_text(visible))
        values.extend(extra_tokens or [])

    if role == "zip_code" or "zip" in blob.lower() or "postal" in blob.lower():
        for m in ZIP_RE.finditer(visible):
            values.append(m.group(1))
            if len(values) >= limit:
                break

    if "npi" in blob.lower():
        for m in NPI_RE.finditer(visible):
            values.append(m.group(1))
            if len(values) >= limit:
                break

    # Host is only a filter hint, never a made-up city.
    host = (urlparse(page_url).netloc or "").lower()
    if host.endswith(".gov") and role in {"city", "address", None}:
        values = [v for v in values if "," in v or v in (extra_tokens or [])] or values

    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        val = " ".join(str(raw).split())
        key = val.lower()
        if not val or key in seen or len(val) < 2 or len(val) > 80:
            continue
        if val.isdigit() and not (
            role == "zip_code" or "zip" in blob.lower() or "npi" in blob.lower()
        ):
            continue
        seen.add(key)
        cleaned.append(val)
        if len(cleaned) >= limit:
            break
    return cleaned


def llm_values_for_field(
    *,
    html: str,
    page_url: str,
    field: dict[str, Any],
    provider: str,
    api_key: str,
    model: str | None = None,
    limit: int = 6,
) -> list[str]:
    """Ask the configured LLM for values that already fit this page. Empty if no key."""
    if not api_key:
        return []
    from shared.llm_client import chat, extract_json_object

    soup = BeautifulSoup(html or "", "lxml")
    excerpt = soup.get_text(" ", strip=True)[:4_000]
    label = field.get("label") or field.get("name") or "field"
    ph = field.get("placeholder") or ""
    try:
        resp = chat(
            provider=provider,
            api_key=api_key,
            model=model,
            system=(
                "You pick realistic sample inputs for a web form. "
                "Use ONLY places, codes, or terms that appear in the page excerpt "
                "or that clearly match that site's country/audience (e.g. a *.gov site → US). "
                "Never invent an unrelated foreign city. "
                "Return JSON: {\"values\": [\"...\"]} with 1-6 short strings."
            ),
            user=(
                f"URL: {page_url}\nField: {label}\nPlaceholder: {ph}\n\n"
                f"Page excerpt:\n{excerpt}"
            ),
            temperature=0.1,
            timeout=45,
        )
        data = extract_json_object(resp.text) or {}
        raw = data.get("values") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            return []
        out: list[str] = []
        for item in raw:
            val = " ".join(str(item).split())
            if 2 <= len(val) <= 80:
                out.append(val)
            if len(out) >= limit:
                break
        return out
    except Exception:  # noqa: BLE001
        return []


def text_jobs_from_context(
    *,
    html: str,
    page_url: str,
    fields: list[dict[str, Any]],
    extra_tokens: list[str] | None = None,
    llm: dict[str, str] | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Build fill jobs for iterate-worthy text boxes that have no suggestion list."""
    jobs: list[dict[str, Any]] = []
    for field in fields:
        ftype = (field.get("field_type") or "text").lower()
        if ftype in {"select", "checkbox", "radio", "hidden"}:
            continue
        role = field_role(field)
        blob = " ".join(
            str(field.get(k) or "") for k in ("label", "placeholder", "name", "key")
        ).lower()
        interesting = role in {"address", "city", "zip_code", "search"} or any(
            x in blob for x in ("city", "location", "zip", "postal", "address", "search", "npi")
        )
        if not interesting:
            continue
        values = context_values_for_field(
            html=html,
            page_url=page_url,
            field=field,
            extra_tokens=extra_tokens,
            limit=limit,
        )
        if not values and llm and llm.get("api_key"):
            values = llm_values_for_field(
                html=html,
                page_url=page_url,
                field=field,
                provider=llm.get("provider") or "anthropic",
                api_key=llm["api_key"],
                model=llm.get("model"),
                limit=limit,
            )
        name = str(field.get("label") or field.get("name") or "field")
        for val in values:
            jobs.append(
                {
                    "kind": "text",
                    "name": name,
                    "css": field.get("css") or "",
                    "value": val,
                    "label": val,
                    "source": "page_context",
                }
            )
            if len(jobs) >= limit:
                return jobs
    return jobs
