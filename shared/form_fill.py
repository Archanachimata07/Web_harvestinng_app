"""Fill a discovered HTML form with Playwright and return page HTML after submit.

Prefers an already-verified Chrome session via CDP (DoorDash / Cloudflare),
so cookies like cf_clearance are reused instead of opening a fresh blocked browser.
"""

from __future__ import annotations

import time
from typing import Any

from shared.result import ScrapeResult, looks_blocked


def fill_discovered_form(
    url: str,
    *,
    form: dict[str, Any],
    values: dict[str, str],
    headed: bool = False,
    timeout_ms: int = 60_000,
    settle_ms: int = 5_000,
    submit: bool = True,
    cdp_port: int | None = None,
    browser_profile: str | None = None,
) -> ScrapeResult:
    """
    Open URL, fill discovered form fields from `values` (keyed by field key/name),
    optionally click submit, return rendered HTML.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=0.0,
            engine="playwright:form_fill",
            blocked=True,
            error="playwright is not installed",
        )

    started = time.perf_counter()
    last_error: str | None = None
    owns_browser = True

    with sync_playwright() as p:
        browser = None
        context = None
        page = None
        engine_label = "playwright:form_fill"

        # --- Prefer verified Chrome (CDP) ---
        if cdp_port:
            from shared.chrome_cdp import cdp_ready

            if cdp_ready(int(cdp_port)):
                try:
                    browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{int(cdp_port)}")
                    owns_browser = False
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = context.pages[0] if context.pages else context.new_page()
                    engine_label = f"cdp:{cdp_port}:form_fill"
                except Exception as exc:  # noqa: BLE001
                    last_error = f"CDP connect failed: {exc}"
                    browser = None

        # --- Else persistent profile / fresh launch ---
        if page is None:
            from engines.playwright_engine.scraper import (
                _IGNORE_DEFAULT_ARGS,
                _browser_args,
            )
            from pathlib import Path

            if browser_profile:
                profile = Path(browser_profile).expanduser().resolve()
                profile.mkdir(parents=True, exist_ok=True)
                launch_kwargs: dict[str, Any] = {
                    "user_data_dir": str(profile),
                    "headless": not headed,
                    "args": [*_browser_args(headless=not headed), "--disable-http2"],
                    "ignore_default_args": list(_IGNORE_DEFAULT_ARGS),
                    "viewport": {"width": 1365, "height": 900},
                    "locale": "en-US",
                    "ignore_https_errors": True,
                }
                try:
                    context = p.chromium.launch_persistent_context(
                        channel="chrome", **launch_kwargs
                    )
                except Exception:  # noqa: BLE001
                    launch_kwargs.pop("channel", None)
                    context = p.chromium.launch_persistent_context(**launch_kwargs)
                page = context.pages[0] if context.pages else context.new_page()
                engine_label = "playwright:form_fill:persistent"
                owns_browser = True
                browser = context  # close via context.close()
            else:
                launch_kwargs = {
                    "headless": not headed,
                    "args": [*_browser_args(headless=not headed), "--disable-http2"],
                    "ignore_default_args": list(_IGNORE_DEFAULT_ARGS),
                }
                try:
                    browser = p.chromium.launch(channel="chrome", **launch_kwargs)
                except Exception:  # noqa: BLE001
                    browser = p.chromium.launch(**launch_kwargs)
                context = browser.new_context(
                    viewport={"width": 1365, "height": 900},
                    locale="en-US",
                    ignore_https_errors=True,
                )
                page = context.new_page()
                page.add_init_script(
                    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
                )

        try:
            assert page is not None and context is not None

            response = None
            # On CDP, reuse the already-open tab when it's the same host.
            same_host = False
            try:
                from urllib.parse import urlparse

                same_host = urlparse(page.url).netloc == urlparse(url).netloc and page.url not in (
                    "about:blank",
                    "",
                )
            except Exception:  # noqa: BLE001
                same_host = False

            if not same_host:
                response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(settle_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except Exception:  # noqa: BLE001
                pass

            html_probe = page.content() or ""
            if looks_blocked(response.status if response else 200, html_probe) or (
                "trouble loading the page" in html_probe.lower()
            ):
                return ScrapeResult(
                    url=page.url or url,
                    status_code=(response.status if response else 403),
                    html=html_probe,
                    headers={},
                    cookies={c["name"]: c["value"] for c in context.cookies()},
                    elapsed_seconds=time.perf_counter() - started,
                    engine=engine_label,
                    blocked=True,
                    error=(
                        "Cloudflare blocked this browser session. "
                        "Keep the verified Chrome window open, run "
                        "**Open Chrome for verification** again if needed, "
                        "then scrape while that window is still open (CDP)."
                    ),
                )

            fields = form.get("fields") or []
            for field in fields:
                key = field.get("key") or field.get("name")
                css = field.get("css") or ""
                name = field.get("name") or ""
                label = (field.get("label") or "").lower()
                ftype = (field.get("field_type") or "text").lower()
                raw = values.get(key) if key in values else values.get(name)
                if raw is None or str(raw).strip() == "":
                    if field.get("required"):
                        last_error = f"Missing required field: {field.get('label') or name}"
                    continue
                value = str(raw).strip()
                if any(
                    h in f"{label} {name} {css}".lower()
                    for h in ("select language", "choose language", "language selector")
                ):
                    continue

                is_address = (
                    "address" in label
                    or "HomeAddressAutocomplete" in (css or "")
                    or (name or "").lower()
                    in {"address", "delivery_address", "homeaddressautocomplete"}
                )
                # Never reuse the DoorDash address box for unrelated fields
                # (e.g. "Select Language" was hitting #HomeAddressAutocomplete).
                locator = None
                selectors = [css, f'[name="{name}"]' if name else None]
                if is_address:
                    selectors.extend(
                        [
                            "#HomeAddressAutocomplete",
                            'input[placeholder*="address" i]',
                            'input[aria-label*="address" i]',
                        ]
                    )
                for sel in filter(None, selectors):
                    try:
                        loc = page.locator(sel).first
                        if loc.count() > 0:
                            locator = loc
                            break
                    except Exception:  # noqa: BLE001
                        continue

                if locator is None:
                    last_error = f"Could not find field: {field.get('label') or name or css}"
                    continue

                try:
                    if ftype == "select":
                        try:
                            tag = (locator.evaluate("el => el.tagName") or "").lower()
                        except Exception:  # noqa: BLE001
                            tag = ""
                        if tag == "select":
                            try:
                                locator.select_option(value=value)
                            except Exception:  # noqa: BLE001
                                locator.select_option(label=value)
                        else:
                            _fill_textish(page, locator, value, is_address=is_address)
                    elif ftype in ("checkbox",):
                        if value.lower() in ("1", "true", "yes", "on", "checked"):
                            locator.check(timeout=8_000)
                        else:
                            locator.uncheck(timeout=8_000)
                    elif ftype == "radio":
                        page.locator(
                            f'input[type="radio"][name="{name}"][value="{value}"]'
                        ).first.check(timeout=8_000)
                    else:
                        _fill_textish(
                            page,
                            locator,
                            value,
                            is_address=is_address,
                        )
                except Exception as exc:  # noqa: BLE001
                    last_error = f"Could not fill {field.get('label') or name}: {exc}"

            if submit:
                _submit_form(page, form, settle_ms)

            html = page.content() or ""
            status = response.status if response else 0
            if not status and html:
                status = 200
            if "trouble loading the page" in html.lower():
                status = 403
            blocked = looks_blocked(status, html) or not html or status == 403
            cookies = {c["name"]: c["value"] for c in context.cookies()}
            err = last_error
            if blocked and not err:
                err = "Blocked or empty page after form fill"
            return ScrapeResult(
                url=page.url or url,
                status_code=status,
                html=html,
                headers={},
                cookies=cookies,
                elapsed_seconds=time.perf_counter() - started,
                engine=engine_label,
                blocked=blocked,
                error=err,
            )
        finally:
            if owns_browser:
                try:
                    if browser is not None:
                        browser.close()
                except Exception:  # noqa: BLE001
                    pass


def _fill_textish(page, locator, value: str, *, is_address: bool) -> None:
    locator.wait_for(state="visible", timeout=20_000)
    locator.click(timeout=8_000)
    try:
        locator.fill("")
    except Exception:  # noqa: BLE001
        pass
    # DoorDash address box is an autocomplete — type, then pick a suggestion.
    if is_address:
        locator.type(value, delay=40, timeout=30_000)
        page.wait_for_timeout(1_200)
        picked = False
        for sel in (
            '[role="option"]',
            '[role="listbox"] [role="option"]',
            "ul[role='listbox'] li",
            "[data-testid*='Address'] button",
            "[class*='AddressAutocomplete'] li",
            "[class*='autocomplete'] li",
        ):
            try:
                opt = page.locator(sel).first
                if opt.count() > 0:
                    opt.click(timeout=5_000)
                    picked = True
                    break
            except Exception:  # noqa: BLE001
                continue
        if not picked:
            page.keyboard.press("ArrowDown")
            page.wait_for_timeout(300)
            page.keyboard.press("Enter")
        page.wait_for_timeout(800)
    else:
        locator.fill(value, timeout=15_000)


def _submit_form(page, form: dict[str, Any], settle_ms: int) -> None:
    submit_text = form.get("submit_text") or "Submit"
    clicked = False
    for sel in (
        f'form >> role=button[name="{submit_text}"]',
        f'role=button[name="{submit_text}"]',
        'button[type="submit"]',
        'input[type="submit"]',
        "form button",
        'button:has-text("Save")',
        'button:has-text("Deliver")',
        'button:has-text("Find")',
    ):
        try:
            page.locator(sel).first.click(timeout=4_000)
            clicked = True
            break
        except Exception:  # noqa: BLE001
            continue
    if not clicked:
        try:
            page.keyboard.press("Enter")
        except Exception:  # noqa: BLE001
            pass
    page.wait_for_timeout(max(settle_ms, 2_000))
    try:
        page.wait_for_load_state("networkidle", timeout=20_000)
    except Exception:  # noqa: BLE001
        pass
