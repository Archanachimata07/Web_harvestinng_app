"""
Expand form lists from the live page so the user does not invent values.

- <select> → every option
- address/search combobox → type each seed (city/postcode), collect suggestion rows
Then the crawler fills each value and scrapes.

DoorDash has no public "all addresses" API. Autocomplete suggestions *are* the list.
"""

from __future__ import annotations

from typing import Any

from shared.auto_fill import ADDRESS_SELECTORS, extract_live_fields, field_role, wait_for_page_ready


def parse_seeds(text: str | None, *, fallback_defaults: bool = False) -> list[str]:
    """Only the lines the user typed. Never invent cities or countries."""
    del fallback_defaults  # kept so older callers do not break
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip() and not ln.startswith("#")]
    return list(dict.fromkeys(lines))


def _collect_visible_options(page) -> list[str]:
    texts: list[str] = []
    for sel in (
        "[role='option']",
        "[role='listbox'] [role='option']",
        "ul[role='listbox'] li",
        "[class*='autocomplete'] li",
        "[class*='Suggestion']",
        "[data-testid*='suggestion']",
        "[data-testid*='Address'] li",
    ):
        try:
            loc = page.locator(sel)
            n = min(loc.count(), 40)
            for i in range(n):
                t = (loc.nth(i).inner_text(timeout=800) or "").strip()
                t = " ".join(t.split())
                if t and len(t) > 2:
                    texts.append(t)
        except Exception:  # noqa: BLE001
            continue
    # de-dupe
    return list(dict.fromkeys(texts))


def expand_autocomplete_values(
    page,
    *,
    seeds: list[str],
    max_items: int = 40,
    field: dict[str, Any] | None = None,
) -> list[str]:
    """Type each seed into the address/search box and harvest suggestion labels."""
    fields = [field] if field else extract_live_fields(page)
    target = None
    for f in fields:
        role = field_role(f)
        blob = " ".join(
            str(f.get(k) or "") for k in ("label", "placeholder", "name", "role")
        ).lower()
        if role in {"address", "search", "city"} or "address" in blob or f.get("role") == "combobox":
            target = f
            break
    if not target or not target.get("css"):
        return []

    found: list[str] = []
    css = target["css"]
    # Try known address selectors if the chosen css is missing
    for cand in [css, *ADDRESS_SELECTORS]:
        try:
            if page.locator(cand).first.count() > 0:
                css = cand
                break
        except Exception:  # noqa: BLE001
            continue
    for seed in seeds:
        if len(found) >= max_items:
            break
        try:
            box = page.locator(css).first
            box.click(timeout=8_000)
            box.fill("")
            box.type(seed, delay=35, timeout=20_000)
            page.wait_for_timeout(900)
            for opt in _collect_visible_options(page):
                if opt not in found:
                    found.append(opt)
                if len(found) >= max_items:
                    break
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
        except Exception:  # noqa: BLE001
            continue
    return found[:max_items]


def expand_select_values(page, *, max_items: int = 40) -> dict[str, list[str]]:
    """All non-empty <select> options on the page, keyed by field label/name."""
    out: dict[str, list[str]] = {}
    for field in extract_live_fields(page):
        if (field.get("field_type") or "") != "select":
            continue
        opts = []
        for o in field.get("options") or []:
            label = (o.get("label") or o.get("value") or "").strip()
            if label and label.lower() not in {"select", "choose", "—", "-"}:
                opts.append(label)
        if opts:
            key = str(field.get("label") or field.get("name") or "select")
            out[key] = opts[:max_items]
    return out


def expand_select_jobs(page, *, max_items: int = 40) -> list[dict[str, Any]]:
    """Select options the site published that are worth iterating (city/state/…)."""
    from shared.site_values import should_iterate_select

    jobs: list[dict[str, Any]] = []
    for field in extract_live_fields(page):
        if (field.get("field_type") or "") != "select":
            continue
        name = str(field.get("label") or field.get("name") or "select")
        opts: list[dict[str, str]] = []
        for o in field.get("options") or []:
            label = (o.get("label") or o.get("value") or "").strip()
            value = (o.get("value") or label).strip()
            if label and label.lower() not in {"select", "choose", "—", "-", ""}:
                opts.append({"label": label, "value": value})
        labels = [o["label"] for o in opts]
        if not should_iterate_select(name, labels):
            continue
        for o in opts[:max_items]:
            jobs.append(
                {
                    "name": name,
                    "css": field.get("css") or "",
                    "label": o["label"],
                    "value": o["value"],
                }
            )
            if len(jobs) >= max_items:
                return jobs
    return jobs


def expand_jobs_via_cdp(
    url: str,
    *,
    port: int,
    seeds: list[str],
    max_items: int = 40,
    site_tokens: list[str] | None = None,
    llm: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Attach to verified browser and read iteration values the site published:
    links, select options, autocomplete suggestions (from site tokens or a–z).
    """
    from shared.chrome_cdp import cdp_ready
    from shared.site_crawl import same_site_page_urls
    from shared.site_values import letter_probes, tokens_from_urls

    if not cdp_ready(port):
        return {
            "addresses": [],
            "links": [],
            "selects": {},
            "select_jobs": [],
            "errors": [f"CDP port {port} is not open"],
            "seed_url": url,
        }

    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    addresses: list[str] = []
    selects: dict[str, list[str]] = {}
    select_jobs: list[dict[str, Any]] = []
    context_jobs: list[dict[str, Any]] = []
    links: list[str] = []
    html = ""
    probes = list(seeds or [])
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{int(port)}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()
        try:
            if url and page.url.split("?")[0].rstrip("/") != url.split("?")[0].rstrip("/"):
                page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(2000)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
        wait_for_page_ready(page, timeout_ms=10_000)
        try:
            html = page.content() or ""
            links = same_site_page_urls(html, page.url or url, limit=max_items)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"links: {exc}")
        if not probes:
            probes = list(site_tokens or []) or tokens_from_urls(links, limit=max_items)
        if not probes:
            probes = letter_probes(limit=8)
        try:
            addresses = expand_autocomplete_values(
                page, seeds=probes, max_items=max_items
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"autocomplete: {exc}")
        try:
            selects = expand_select_values(page, max_items=max_items)
            select_jobs = expand_select_jobs(page, max_items=max_items)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"selects: {exc}")
        context_jobs: list[dict[str, Any]] = []
        if not addresses:
            try:
                from shared.auto_fill import extract_live_fields
                from shared.context_fill import text_jobs_from_context

                context_jobs = text_jobs_from_context(
                    html=html,
                    page_url=page.url or url,
                    fields=extract_live_fields(page),
                    extra_tokens=list(site_tokens or []) + tokens_from_urls(links),
                    llm=llm,
                    limit=max_items,
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"context_fill: {exc}")

    return {
        "addresses": addresses,
        "links": links,
        "selects": selects,
        "select_jobs": select_jobs,
        "context_jobs": context_jobs,
        "errors": errors,
        "seed_url": url,
        "seeds_used": probes,
        "probe_source": (
            "user"
            if seeds
            else ("sitemap_or_links" if (site_tokens or tokens_from_urls(links)) else "letters")
        ),
        "html_length": len(html),
    }
