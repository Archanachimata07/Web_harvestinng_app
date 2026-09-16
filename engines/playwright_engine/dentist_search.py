"""
InsureKidsNow.gov Find-a-Dentist search via Playwright.

The public page is only an empty form. Provider listings load after a
browser form submit that POSTs JSON to /ikn-custom/find-dentist/search
(Akamai blocks non-browser clients with 403).
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from shared.result import ScrapeResult, looks_blocked

FIND_DENTIST_PATH = "/find-a-dentist"
SEARCH_PATH_SUFFIX = "/ikn-custom/find-dentist/search"
DEFAULT_URL = "https://www.insurekidsnow.gov/find-a-dentist"

PROVIDER_CSV_FIELDS = [
    "DisplayName",
    "ProviderName",
    "GroupName",
    "FacilityName",
    "ProviderAddress",
    "ProviderCity",
    "ProviderCounty",
    "ProviderStateAbbr",
    "ProviderZip",
    "ProviderPhone",
    "ProviderWeb",
    "DentalSpecialty",
    "LanguageSpoken",
    "AcceptNewPatient",
    "SpecialNeeds",
    "BenefitPlan",
    "StateAbbr",
    "Distance",
    "Latitude",
    "Longitude",
    "FactID",
    "UpdateDate",
]


@dataclass
class DentistSearchParams:
    state: str
    location: str
    benefit_plan: str | None = None
    radius: str | None = None  # e.g. "10", "25" (miles option value)
    url: str = DEFAULT_URL
    wait_plans_ms: int = 20_000
    wait_search_ms: int = 45_000


@dataclass
class DentistSearchOutcome:
    result: ScrapeResult
    providers: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0
    code: str | None = None
    message: str | None = None
    search_payload: dict[str, Any] = field(default_factory=dict)
    form_values: dict[str, Any] = field(default_factory=dict)
    benefit_plans: list[str] = field(default_factory=list)


def is_insurekidsnow_dentist_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:  # noqa: BLE001
        return False
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    if "insurekidsnow.gov" not in host:
        return False
    return path.rstrip("/") == "" or FIND_DENTIST_PATH in path


def normalize_dentist_url(url: str) -> str:
    parsed = urlparse(url)
    if "insurekidsnow.gov" in (parsed.netloc or "").lower():
        return f"{parsed.scheme or 'https'}://{parsed.netloc}{FIND_DENTIST_PATH}"
    return url


def save_providers_csv(path: str | Path, providers: list[dict[str, Any]]) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(PROVIDER_CSV_FIELDS)
    for row in providers:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in providers:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
    return out


def save_providers_json(path: str | Path, payload: dict[str, Any]) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def _pick_plan(options: list[tuple[str, str]], wanted: str | None) -> str | None:
    real = [(v, t) for v, t in options if v and v != "0"]
    if not real:
        return None
    if not wanted:
        return real[0][0]
    needle = wanted.strip().lower()
    for value, text in real:
        if needle == value.lower() or needle == text.lower():
            return value
    for value, text in real:
        if needle in value.lower() or needle in text.lower():
            return value
    return real[0][0]


def search_dentists(
    params: DentistSearchParams,
    *,
    headless: bool = True,
    timeout_ms: int = 90_000,
    settle_ms: int = 4_000,
    proxy: str | None = None,
    extra_headers: dict[str, str] | None = None,
    use_chrome_channel: bool = True,
    max_retries: int = 2,
) -> DentistSearchOutcome:
    """Fill the Find-a-Dentist form in a real browser and capture AJAX providers."""
    from engines.playwright_engine.scraper import PlaywrightConfig, PlaywrightEngine

    engine = PlaywrightEngine(
        PlaywrightConfig(
            headless=headless,
            timeout_ms=timeout_ms,
            settle_ms=settle_ms,
            proxy=proxy,
            extra_headers=extra_headers or {},
            use_chrome_channel=use_chrome_channel,
            max_retries=max_retries,
        )
    )
    return _run_search(engine, params)


def _run_search(engine: Any, params: DentistSearchParams) -> DentistSearchOutcome:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        empty = ScrapeResult(
            url=params.url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=0.0,
            engine="playwright:dentist",
            blocked=True,
            error=(
                "playwright is not installed. Run: "
                "pip install playwright && playwright install chromium"
            ),
        )
        return DentistSearchOutcome(result=empty)

    url = normalize_dentist_url(params.url)
    started = time.perf_counter()
    last_error: str | None = None

    with sync_playwright() as p:
        strategies = engine._launch_strategies(p)
        for strategy_name, browser_type, launch_kwargs in strategies:
            for attempt in range(1, engine.config.max_retries + 1):
                try:
                    browser = browser_type.launch(**launch_kwargs)
                except Exception as exc:  # noqa: BLE001
                    last_error = f"[{strategy_name}] launch failed: {exc}"
                    break

                try:
                    outcome = _search_in_browser(
                        browser,
                        engine,
                        url=url,
                        params=params,
                        strategy_name=strategy_name,
                        started=started,
                    )
                    browser.close()
                    return outcome
                except Exception as exc:  # noqa: BLE001
                    last_error = f"[{strategy_name}] {exc}"
                    try:
                        browser.close()
                    except Exception:  # noqa: BLE001
                        pass
                    if attempt < engine.config.max_retries:
                        time.sleep(engine.config.retry_backoff * attempt)
                        continue
                    break

    failed = ScrapeResult(
        url=url,
        status_code=0,
        html="",
        headers={},
        cookies={},
        elapsed_seconds=round(time.perf_counter() - started, 3),
        engine="playwright:dentist",
        blocked=True,
        error=last_error or "Dentist search failed",
    )
    return DentistSearchOutcome(result=failed)


def _search_in_browser(
    browser,
    engine,
    *,
    url: str,
    params: DentistSearchParams,
    strategy_name: str,
    started: float,
) -> DentistSearchOutcome:
    context_kwargs: dict[str, Any] = {
        "viewport": {"width": 1365, "height": 900},
        "locale": "en-US",
        "ignore_https_errors": True,
        "user_agent": engine.config.user_agent
        or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
    }
    if engine.config.extra_headers:
        context_kwargs["extra_http_headers"] = engine.config.extra_headers

    context = browser.new_context(**context_kwargs)
    page = context.new_page()
    page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )

    search_bodies: list[dict[str, Any]] = []

    def on_response(response) -> None:
        if SEARCH_PATH_SUFFIX not in response.url:
            return
        try:
            text = response.text()
            data = json.loads(text) if text else {}
            if isinstance(data, dict):
                search_bodies.append(data)
        except Exception:  # noqa: BLE001
            pass

    page.on("response", on_response)

    response = None
    nav_error = None
    for wait_until in (engine.config.wait_until, "load", "commit"):
        try:
            response = page.goto(url, wait_until=wait_until, timeout=engine.config.timeout_ms)
            nav_error = None
            break
        except Exception as exc:  # noqa: BLE001
            nav_error = exc
    if nav_error is not None and response is None:
        raise nav_error

    page.wait_for_timeout(engine.config.settle_ms)
    try:
        page.wait_for_load_state("networkidle", timeout=15_000)
    except Exception:  # noqa: BLE001
        pass

    form = page.locator("#find-a-dentist-form")
    form.wait_for(state="visible", timeout=30_000)

    state_value = params.state.strip().upper()
    page.locator('select[name="state"]').first.select_option(state_value)

    plan_select = page.locator('select[name="benefit_plan"]').first
    deadline = time.perf_counter() + (params.wait_plans_ms / 1000.0)
    options: list[tuple[str, str]] = []
    while time.perf_counter() < deadline:
        opts = plan_select.locator("option").all()
        options = [
            (o.get_attribute("value") or "", (o.inner_text() or "").strip()) for o in opts
        ]
        if any(v and v != "0" for v, _ in options):
            break
        page.wait_for_timeout(300)

    plan_value = _pick_plan(options, params.benefit_plan)
    if not plan_value:
        html = page.content() or ""
        status = response.status if response else 0
        blocked = looks_blocked(status, html) or not html
        result = ScrapeResult(
            url=page.url,
            status_code=status or 200,
            html=html,
            headers=dict(response.headers) if response else {},
            cookies={c["name"]: c["value"] for c in context.cookies()},
            elapsed_seconds=round(time.perf_counter() - started, 3),
            engine=f"playwright:dentist:{strategy_name}",
            blocked=True,
            error=f"No benefit plans loaded for state={state_value}",
        )
        return DentistSearchOutcome(
            result=result,
            benefit_plans=[t for v, t in options if v and v != "0"],
            form_values={"state": state_value, "location": params.location},
        )

    plan_select.select_option(plan_value)
    page.locator('input[name="location"]').first.fill(params.location)

    if params.radius and page.locator('select[name="radius"]').count():
        radius_sel = page.locator('select[name="radius"]').first
        try:
            radius_sel.select_option(params.radius)
        except Exception:  # noqa: BLE001
            try:
                radius_sel.select_option(label=f"{params.radius} miles")
            except Exception:  # noqa: BLE001
                pass

    before = len(search_bodies)
    page.locator("input.dentist-ajax-submit").first.click()

    wait_deadline = time.perf_counter() + (params.wait_search_ms / 1000.0)
    while time.perf_counter() < wait_deadline and len(search_bodies) <= before:
        page.wait_for_timeout(250)

    # Extra settle for DOM render
    page.wait_for_timeout(1_500)

    html = page.content() or ""
    status = response.status if response else 0
    if not status and html:
        status = 200

    data = search_bodies[-1] if search_bodies else {}
    providers = list(data.get("providers") or []) if isinstance(data, dict) else []
    total = int(data.get("total") or len(providers)) if isinstance(data, dict) else 0
    code = data.get("code") if isinstance(data, dict) else None
    message = data.get("message") if isinstance(data, dict) else None

    form_values = {
        "state": state_value,
        "benefit_plan": plan_value,
        "location": params.location,
        "radius": params.radius,
    }

    error = None
    blocked = False
    if looks_blocked(status, html):
        blocked = True
        error = "Access denied / bot challenge on Find-a-Dentist page"
    elif not search_bodies:
        blocked = True
        error = "No response from /ikn-custom/find-dentist/search"
    elif code == "STD002":
        error = (
            f"{message or 'Location could not be determined'}. "
            "Try a city name like 'Los Angeles, CA' (bare ZIP often fails)."
        )
    elif code and code not in ("GEN001",) and total == 0 and not providers:
        error = message or f"Search returned code {code}"

    result = ScrapeResult(
        url=page.url,
        status_code=status,
        html=html,
        headers=dict(response.headers) if response else {},
        cookies={c["name"]: c["value"] for c in context.cookies()},
        elapsed_seconds=round(time.perf_counter() - started, 3),
        engine=f"playwright:dentist:{strategy_name}",
        blocked=blocked,
        error=error,
    )

    # Drop bulky HTML from stored search payload copy
    slim = {k: v for k, v in data.items() if k != "html"} if isinstance(data, dict) else {}

    return DentistSearchOutcome(
        result=result,
        providers=providers,
        total=total,
        code=code,
        message=message,
        search_payload=slim,
        form_values=form_values,
        benefit_plans=[t for v, t in options if v and v != "0"],
    )


def dentist_meta_from_outcome(outcome: DentistSearchOutcome) -> dict[str, Any]:
    return {
        "dentist_search": True,
        "dentist_form": outcome.form_values,
        "dentist_code": outcome.code,
        "dentist_message": outcome.message,
        "dentist_total": outcome.total,
        "dentist_returned": len(outcome.providers),
        "dentist_benefit_plans": outcome.benefit_plans,
        "providers": outcome.providers,
        "provider_count": len(outcome.providers),
    }
