#!/usr/bin/env python3
"""
Unified CLI for Cloudflare scraping engines.

Engines:
  cloudscraper | playwright | flaresolverr | auto

Examples:
  python main.py auto https://merchants.doordash.com/ --profile doordash --csv
  python main.py playwright https://www.zomato.com/ --sitemap --max-urls 20 --csv
  python main.py playwright https://www.zomato.com/ --no-sitemap
  python main.py auto https://example.com --sitemap-url https://example.com/sitemap.xml
  python main.py playwright urls.txt --batch --rpm 6 --structured
  python main.py playwright https://example.com/blog --max-pages 10 --no-follow-links
  python main.py playwright https://example.com/blog --no-paginate
  python main.py playwright https://www.insurekidsnow.gov/find-a-dentist \\
      --dentist-state CA --dentist-location "Los Angeles, CA" --csv
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from shared.extract import (
    PROFILES,
    available_profiles,
    save_structured_csv,
    save_structured_json,
    structured_from_result,
)
from shared.fallback import scrape_with_fallback
from shared.rate_limit import RateLimiter
from shared.result import (
    default_output_dir,
    enrich_payload,
    new_run_stamp,
    safe_page_stem,
    site_slug,
)
from shared.sitemap import is_site_root, resolve_crawl_urls


ENGINES = ("cloudscraper", "playwright", "flaresolverr", "auto")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape with cloudscraper, Playwright, FlareSolverr, or auto-fallback.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "engine",
        choices=ENGINES,
        help="Engine to use. 'auto' tries cloudscraper → playwright → flaresolverr",
    )
    parser.add_argument("target", help="URL, or URL list file with --batch")
    parser.add_argument("--batch", action="store_true", help="Treat target as URL list file")
    parser.add_argument("--selector", default=None, help="CSS selector to extract")
    parser.add_argument("--extract-links", action="store_true", help="Include page links")
    parser.add_argument(
        "--structured",
        action="store_true",
        help="Extract structured fields (title, h1, CTAs, FAQs, etc.)",
    )
    parser.add_argument(
        "--profile",
        default="generic",
        choices=available_profiles(),
        help="Metadata-driven extract profile from profiles/*.json",
    )
    parser.add_argument(
        "--csv",
        action="store_true",
        help="Also write structured CSV under the engine output folder",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Override output directory (default: output/<engine>/<site-host>/)",
    )
    parser.add_argument("--save-html", default=None, help="Extra HTML copy path")
    parser.add_argument("--save-json", default=None, help="Extra JSON copy path")
    parser.add_argument("--stop-on-block", action="store_true")
    parser.add_argument("--proxy", default=None, help="Proxy URL or PROXY_URL in .env")
    parser.add_argument(
        "--header",
        action="append",
        default=[],
        metavar="KEY:VALUE",
        help="Extra request header (repeatable)",
    )
    parser.add_argument(
        "--rpm",
        type=float,
        default=0,
        help="Max requests per minute (0 = unlimited beyond min/max delay)",
    )
    parser.add_argument(
        "--min-delay",
        type=float,
        default=1.0,
        help="Minimum random delay between requests (seconds)",
    )
    parser.add_argument(
        "--max-delay",
        type=float,
        default=3.0,
        help="Maximum random delay between requests (seconds)",
    )

    # cloudscraper-specific
    parser.add_argument("--browser", default="chrome", choices=["chrome", "firefox"])
    parser.add_argument(
        "--platform",
        default="windows",
        choices=["windows", "linux", "darwin", "android", "ios"],
    )
    parser.add_argument("--delay", type=float, default=5.0, help="cloudscraper JS delay")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--interpreter", default=None, choices=["native", "nodejs", "js2py"])
    parser.add_argument("--captcha-provider", default=None)
    parser.add_argument("--captcha-api-key", default=None)
    parser.add_argument("--debug", action="store_true")

    # playwright / flaresolverr
    parser.add_argument("--headed", action="store_true", help="Show Playwright browser")
    parser.add_argument(
        "--wait-human-seconds",
        type=int,
        default=0,
        help="Keep headed browser open N seconds so you can pass bot/human verification",
    )
    parser.add_argument(
        "--browser-profile",
        default=None,
        help="Persistent Playwright profile dir (reuses cookies after you pass a bot check)",
    )
    parser.add_argument("--settle-ms", type=int, default=5000)
    parser.add_argument("--timeout-ms", type=int, default=60000)
    parser.add_argument(
        "--flaresolverr-url",
        default=None,
        help="FlareSolverr API URL (default http://localhost:8191/v1)",
    )
    parser.add_argument(
        "--auto-order",
        default="cloudscraper,playwright,flaresolverr",
        help="Comma-separated engine order for 'auto'",
    )

    # Sitemap crawling
    parser.add_argument(
        "--sitemap",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Crawl sitemap URLs. Default: ON for site-root URLs (https://site.com/), "
            "OFF for deep page URLs. Use --sitemap / --no-sitemap to force."
        ),
    )
    parser.add_argument(
        "--sitemap-url",
        action="append",
        default=[],
        metavar="URL",
        help="Explicit sitemap URL (repeatable). Skips auto-discovery when set.",
    )
    parser.add_argument(
        "--sitemap-file",
        action="append",
        default=[],
        metavar="PATH",
        help="Local sitemap XML/.gz file (repeatable). Skips auto-discovery when set.",
    )
    parser.add_argument(
        "--max-urls",
        type=int,
        default=50,
        help="Max pages to scrape (sitemap + in-site links)",
    )
    parser.add_argument(
        "--max-sitemaps",
        type=int,
        default=30,
        help="Max leaf sitemap files that contain page URLs",
    )
    parser.add_argument(
        "--crawl-depth",
        type=int,
        default=3,
        help="How many link hops from the seed URL to follow (same site)",
    )
    parser.add_argument(
        "--no-follow-links",
        action="store_true",
        help="Do not BFS-follow in-site links; sitemap/seed only",
    )

    # Pagination (listing "next page" links, in addition to sitemap crawling)
    parser.add_argument(
        "--paginate",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Follow 'next page' links on listing pages (rel=next, Next/» links, numbered pagination, ?page=N).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=20,
        help="Max pagination hops to follow per listing chain",
    )
    parser.add_argument(
        "--pagination-selector",
        default=None,
        help="Custom CSS selector for the 'next page' link/element (overrides auto-detection)",
    )

    # InsureKidsNow Find-a-Dentist (Playwright form + AJAX capture)
    parser.add_argument(
        "--dentist-state",
        default=None,
        help="US state code for InsureKidsNow Find-a-Dentist (e.g. CA). Implies dentist search.",
    )
    parser.add_argument(
        "--dentist-location",
        default=None,
        help="City/address for dentist search (prefer 'City, ST'; bare ZIP often fails geocoding).",
    )
    parser.add_argument(
        "--dentist-plan",
        default=None,
        help="Benefit plan value/label substring (default: first plan for the state).",
    )
    parser.add_argument(
        "--dentist-radius",
        default=None,
        help="Search radius miles option value (e.g. 10, 25).",
    )

    # Medicare Care Compare hospitals (CMS Provider Data Catalog)
    parser.add_argument("--medicare-state", default=None, help="State code for hospital search (e.g. CA)")
    parser.add_argument("--medicare-city", default=None, help="Optional city filter (e.g. Los Angeles)")
    parser.add_argument("--medicare-limit", default=None, help="Max hospital rows (default 50)")

    # CMS NPPES NPI Registry
    parser.add_argument("--nppes-state", default=None, help="State code for NPPES search (e.g. CA)")
    parser.add_argument("--nppes-city", default=None, help="Optional city for NPPES")
    parser.add_argument("--nppes-postal-code", default=None, help="Optional ZIP for NPPES")
    parser.add_argument("--nppes-taxonomy", default=None, help="Optional taxonomy description (e.g. Dentist)")
    parser.add_argument("--nppes-limit", default=None, help="Max NPPES rows (default 50)")

    parser.add_argument(
        "--adapter-page-harvest",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "When a site adapter runs, also scrape the live landing page HTML "
            "for title/meta/profile fields (default: on)."
        ),
    )

    return parser.parse_args()


def parse_headers(raw: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in raw:
        if ":" not in item:
            raise SystemExit(f"Invalid --header (expected KEY:VALUE): {item}")
        key, value = item.split(":", 1)
        headers[key.strip()] = value.strip()
    return headers


def load_urls(target: str, batch: bool) -> list[str]:
    if not batch:
        return [target]
    path = Path(target)
    if not path.exists():
        raise SystemExit(f"URL list file not found: {target}")
    urls = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        raise SystemExit(f"No URLs found in {target}")
    return urls


def engine_builders(args: argparse.Namespace) -> dict[str, Callable[[], Any]]:
    proxy = args.proxy or os.getenv("PROXY_URL")
    headers = parse_headers(args.header)
    builders: dict[str, Callable[[], Any]] = {}

    def cloudscraper_builder():
        from engines.cloudscraper_engine.scraper import CloudscraperConfig, CloudscraperEngine

        return CloudscraperEngine(
            CloudscraperConfig(
                browser=args.browser,
                platform=args.platform,
                delay=args.delay,
                interpreter=args.interpreter,
                timeout=args.timeout,
                max_retries=args.retries,
                min_request_delay=0,
                max_request_delay=0,
                proxy=proxy,
                captcha_provider=args.captcha_provider or os.getenv("CAPTCHA_PROVIDER"),
                captcha_api_key=args.captcha_api_key or os.getenv("CAPTCHA_API_KEY"),
                debug=args.debug,
                extra_headers=headers,
            )
        )

    def playwright_builder():
        from engines.playwright_engine.scraper import PlaywrightConfig, PlaywrightEngine
        from shared.site_adapters import parse_generic_options

        opts = parse_generic_options(args)
        settle = int(args.settle_ms or 5000)
        if opts.get("settle_ms"):
            settle = max(settle, int(opts["settle_ms"]))
        profile = getattr(args, "browser_profile", None) or None
        wait_human = int(getattr(args, "wait_human_seconds", 0) or 0)
        return PlaywrightEngine(
            PlaywrightConfig(
                headless=not args.headed,
                timeout_ms=args.timeout_ms,
                settle_ms=settle,
                proxy=proxy,
                extra_headers=headers,
                max_retries=args.retries,
                wait_selector=opts.get("wait_selector"),
                click_selector=opts.get("click_selector"),
                scroll_rounds=int(opts.get("scroll_rounds") or 0),
                wait_human_seconds=wait_human,
                user_data_dir=profile,
                autofill={
                    "address": getattr(args, "autofill_address", "") or "",
                    "city": getattr(args, "autofill_city", "") or "",
                    "zip_code": getattr(args, "autofill_zip", "") or "",
                    "email": getattr(args, "autofill_email", "") or "",
                    "search": getattr(args, "autofill_search", "") or "",
                    "submit": getattr(args, "autofill_submit", True),
                },
            )
        )

    def flaresolverr_builder():
        from engines.flaresolverr_engine.scraper import FlareSolverrConfig, FlareSolverrEngine

        return FlareSolverrEngine(
            FlareSolverrConfig(
                api_url=args.flaresolverr_url
                or os.getenv("FLARESOLVERR_URL")
                or "http://localhost:8191/v1",
                max_timeout_ms=args.timeout_ms,
                proxy=proxy,
                max_retries=args.retries,
            )
        )

    builders["cloudscraper"] = cloudscraper_builder
    builders["playwright"] = playwright_builder
    builders["flaresolverr"] = flaresolverr_builder
    return builders


def _safe_print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", errors="replace").decode("ascii"))


def print_summary(payload: dict) -> None:
    _safe_print(f"Engine:       {payload.get('engine')}")
    _safe_print(f"URL:          {payload.get('url')}")
    _safe_print(f"Status:       {payload.get('status_code')}")
    _safe_print(f"Blocked:      {payload.get('blocked')}")
    cf = payload.get("cloudflare")
    if cf is not None:
        label = "Yes" if cf else "No"
        if payload.get("cloudflare_challenge"):
            label += " (challenge)"
        _safe_print(f"Cloudflare:   {label}")
    _safe_print(f"Elapsed (s):  {payload.get('elapsed_seconds')}")
    if payload.get("title"):
        _safe_print(f"Title:        {payload['title']}")
    if payload.get("h1") or payload.get("headline"):
        _safe_print(f"H1:           {payload.get('h1') or payload.get('headline')}")
    if payload.get("error"):
        _safe_print(f"Error:        {payload['error']}")
    if payload.get("matches") is not None:
        _safe_print(f"Matches ({len(payload['matches'])}):")
        for i, text in enumerate(payload["matches"][:10], 1):
            _safe_print(f"  {i}. {text[:200]}")
    if payload.get("ctas"):
        _safe_print(f"CTAs:         {', '.join(payload['ctas'][:8])}")
    if payload.get("faqs") is not None:
        _safe_print(f"FAQs:         {len(payload['faqs'])}")
    if payload.get("link_count") is not None:
        _safe_print(f"Links:        {payload['link_count']}")
    elif payload.get("links") is not None and isinstance(payload["links"], list):
        _safe_print(f"Links:        {len(payload['links'])}")
    if payload.get("attempts"):
        _safe_print("Attempts:")
        for a in payload["attempts"]:
            err = a.get("error")
            if isinstance(err, str) and len(err) > 120:
                err = err[:117] + "..."
            _safe_print(
                f"  - {a.get('engine')}: status={a.get('status_code')} "
                f"blocked={a.get('blocked')} err={err}"
            )
    if payload.get("preview"):
        _safe_print(f"Preview:      {payload['preview'][:250]}...")
    if payload.get("dentist_search"):
        _safe_print(f"Dentist code: {payload.get('dentist_code')}")
        _safe_print(f"Dentist msg:  {payload.get('dentist_message')}")
        _safe_print(
            f"Providers:    {payload.get('dentist_returned')} returned "
            f"/ {payload.get('dentist_total')} total"
        )
        form = payload.get("dentist_form") or {}
        if form:
            _safe_print(
                f"Search:       state={form.get('state')} "
                f"plan={form.get('benefit_plan')} loc={form.get('location')}"
            )


def build_payload(args: argparse.Namespace, result, attempts=None) -> dict:
    from shared.page_text import (
        strip_readable_appendix,
        visible_text,
        with_readable_appendix,
    )

    if args.structured:
        payload = structured_from_result(result, profile=args.profile)
        if args.selector:
            # select against clean HTML
            original = result.html
            result.html = strip_readable_appendix(result.html)
            try:
                payload["matches"] = result.select(args.selector)
            finally:
                result.html = original
    else:
        payload = enrich_payload(
            result, selector=args.selector, extract_links=args.extract_links
        )

    if attempts is not None:
        payload["attempts"] = attempts

    # Always attach full visible page text (sitemap runs + adapters).
    clean_html = strip_readable_appendix(result.html)
    text = visible_text(clean_html)
    payload["page_text"] = text
    payload["page_text_length"] = len(text)
    if not (payload.get("title") or "").strip():
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(clean_html or "", "lxml")
            if soup.title and soup.title.string:
                payload["title"] = soup.title.string.strip()
                payload["page_title"] = payload["title"]
        except Exception:  # noqa: BLE001
            pass
    elif not payload.get("page_title"):
        payload["page_title"] = payload.get("title")

    payload["_readable_html"] = with_readable_appendix(
        clean_html,
        page_text=text,
        title=payload.get("title") or payload.get("page_title"),
        providers=payload.get("providers") if isinstance(payload.get("providers"), list) else None,
        adapter_label=payload.get("adapter_label"),
    )
    return payload


def merge_adapter_meta(payload: dict, meta: dict | None) -> dict:
    """Merge site-adapter / page-harvest meta and backfill empty title fields."""
    if not meta:
        return payload
    from shared.page_text import with_readable_appendix

    existing_text = payload.get("page_text") or ""
    clean = {k: v for k, v in meta.items() if not str(k).startswith("_")}
    incoming_text = clean.get("page_text") or ""
    payload.update(clean)
    if len(existing_text) > len(incoming_text):
        payload["page_text"] = existing_text
        payload["page_text_length"] = len(existing_text)
    else:
        payload["page_text_length"] = len(payload.get("page_text") or "")

    if not (payload.get("title") or "").strip() and payload.get("page_title"):
        payload["title"] = payload["page_title"]
    bad_h1 = {"harvested page text", "visible text", "adapter results"}
    if (payload.get("h1") or "").strip().lower() in bad_h1:
        payload["h1"] = ""
    if not (payload.get("h1") or "").strip() and payload.get("page_title"):
        payload["h1"] = str(payload["page_title"]).split("|")[0].strip()

    # Rebuild appendix so provider tables + page_text both appear in saved HTML
    from shared.page_text import strip_readable_appendix

    base_clean = strip_readable_appendix(
        payload.get("_readable_html") or meta.get("_readable_html") or ""
    )
    payload["_readable_html"] = with_readable_appendix(
        base_clean or "<!doctype html><html><head></head><body></body></html>",
        page_text=payload.get("page_text") or "",
        title=payload.get("title") or payload.get("page_title"),
        providers=payload.get("providers") if isinstance(payload.get("providers"), list) else None,
        adapter_label=payload.get("adapter_label"),
    )
    return payload


def save_result(
    out_dir: Path,
    stem: str,
    payload: dict,
    result,
    *,
    extra_html: str | None,
    extra_json: str | None,
    write_csv: bool,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    # Prefer appendix HTML (includes visible page_text block) when present
    readable = payload.pop("_readable_html", None)
    html_to_save = readable if isinstance(readable, str) and readable.strip() else result.html
    html_path = out_dir / f"{stem}.html"
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_to_save or "", encoding="utf-8")
    print(f"HTML saved:   {html_path}")

    json_path = out_dir / f"{stem}.json"
    # Drop huge internal-only keys from on-disk JSON? keep page_text — that's the point
    json_payload = {k: v for k, v in payload.items() if not str(k).startswith("_")}
    json_path.write_text(json.dumps(json_payload, indent=2), encoding="utf-8")
    print(f"JSON saved:   {json_path}")

    if write_csv:
        csv_path = save_structured_csv(out_dir / f"{stem}.csv", [json_payload])
        print(f"CSV saved:    {csv_path}")

    if extra_html:
        Path(extra_html).parent.mkdir(parents=True, exist_ok=True)
        Path(extra_html).write_text(html_to_save or "", encoding="utf-8")
        print(f"HTML copy:    {extra_html}")
    if extra_json:
        Path(extra_json).parent.mkdir(parents=True, exist_ok=True)
        Path(extra_json).write_text(json.dumps(json_payload, indent=2), encoding="utf-8")
        print(f"JSON copy:    {extra_json}")


def dentist_search_requested(args: argparse.Namespace) -> bool:
    return bool(args.dentist_state and args.dentist_location)


def scrape_dentist_search(args: argparse.Namespace, url: str):
    """Playwright form-fill + AJAX capture for InsureKidsNow dentist listings."""
    from engines.playwright_engine.dentist_search import (
        DentistSearchParams,
        dentist_meta_from_outcome,
        search_dentists,
    )

    proxy = args.proxy or os.getenv("PROXY_URL")
    headers = parse_headers(args.header)
    outcome = search_dentists(
        DentistSearchParams(
            state=args.dentist_state,
            location=args.dentist_location,
            benefit_plan=args.dentist_plan,
            radius=args.dentist_radius,
            url=url,
        ),
        headless=not args.headed,
        timeout_ms=args.timeout_ms,
        settle_ms=args.settle_ms,
        proxy=proxy,
        extra_headers=headers,
        max_retries=args.retries,
    )
    return outcome.result, None, dentist_meta_from_outcome(outcome)


def scrape_one(args: argparse.Namespace, url: str, builders: dict):
    """
    Scrape one URL.

    When a site adapter matches and is ready, it collects structured listings
    (providers). By default we ALSO harvest the live page HTML. Adapter landing
    pages are often JS SPAs — cloudscraper returns an empty shell, so page
    harvest prefers Playwright and always embeds readable text in the saved HTML.
    """
    from shared.page_text import (
        html_has_visible_text,
        visible_text,
        with_readable_appendix,
    )
    from shared.site_adapters import (
        match_adapter,
        parse_generic_options,
        run_matching_adapter,
    )

    harvest_page = getattr(args, "adapter_page_harvest", True)
    if harvest_page is None:
        harvest_page = True

    opts = parse_generic_options(args)
    needs_browser = bool(
        opts.get("force_playwright")
        or opts.get("wait_selector")
        or opts.get("click_selector")
        or opts.get("scroll_rounds")
    )

    adapted = run_matching_adapter(url, args, args=args)

    # Verified Edge/Chrome + auto-fill (every sitemap URL). Set address once in the UI.
    cdp_port = getattr(args, "cdp_port", None)
    if adapted is None and cdp_port:
        from shared.auto_fill import AutofillDefaults
        from shared.chrome_cdp import harvest_via_cdp

        defaults = AutofillDefaults.from_mapping(
            {
                "address": getattr(args, "autofill_address", "") or "",
                "city": getattr(args, "autofill_city", "") or "",
                "zip_code": getattr(args, "autofill_zip", "") or "",
                "email": getattr(args, "autofill_email", "") or "",
                "search": getattr(args, "autofill_search", "") or "",
                "submit": getattr(args, "autofill_submit", False),
            }
        )
        result, fill_meta = harvest_via_cdp(
            url,
            port=int(cdp_port),
            defaults=defaults,
            settle_ms=int(getattr(args, "settle_ms", 5_000) or 5_000),
            navigate=True,
            choice=getattr(args, "iteration_choice", None),
        )
        meta = {
            "site_adapter": "autofill_cdp",
            "adapter_label": "Auto-fill (verified browser)",
            "autofill": {
                "filled": (fill_meta or {}).get("filled") or [],
                "submitted": (fill_meta or {}).get("submitted"),
                "fields_seen": (fill_meta or {}).get("fields_seen"),
                "errors": (fill_meta or {}).get("errors") or [],
            },
        }
        return result, None, meta

    # Dynamic form discovery path (any site): fill discovered fields then capture HTML
    if adapted is None and getattr(args, "use_discovered_form", False) and getattr(
        args, "discovered_form", None
    ):
        from shared.form_fill import fill_discovered_form

        form = args.discovered_form
        values = getattr(args, "discovered_form_values", None) or {}
        target = getattr(args, "discovered_form_url", None) or url
        result = fill_discovered_form(
            target,
            form=form if isinstance(form, dict) else {},
            values=values if isinstance(values, dict) else {},
            headed=bool(getattr(args, "headed", False)),
            timeout_ms=int(getattr(args, "timeout_ms", 60_000) or 60_000),
            settle_ms=int(getattr(args, "settle_ms", 5_000) or 5_000),
            submit=bool(getattr(args, "discovered_form_submit", True)),
            cdp_port=getattr(args, "cdp_port", None),
            browser_profile=getattr(args, "browser_profile", None) or None,
        )
        meta = {
            "site_adapter": "discovered_form",
            "adapter_label": f"Discovered form · {form.get('name') if isinstance(form, dict) else 'form'}",
            "discovered_form": {
                "name": form.get("name") if isinstance(form, dict) else None,
                "action": form.get("action") if isinstance(form, dict) else None,
                "method": form.get("method") if isinstance(form, dict) else None,
                "field_count": len((form.get("fields") if isinstance(form, dict) else None) or []),
            },
            "discovered_form_values": {
                k: v for k, v in (values or {}).items() if v not in (None, "")
            },
        }
        return result, None, meta

    def _apply_pw_opts(engine: Any) -> Any:
        if hasattr(engine, "config"):
            settle = max(int(getattr(engine.config, "settle_ms", 0) or 0), 5_000)
            if opts.get("settle_ms"):
                settle = max(settle, int(opts["settle_ms"]))
            engine.config.settle_ms = settle
            engine.config.wait_selector = opts.get("wait_selector")
            engine.config.click_selector = opts.get("click_selector")
            engine.config.scroll_rounds = int(opts.get("scroll_rounds") or 0)
        return engine

    def _normal_fetch(target: str):
        if needs_browser:
            return _playwright_fetch(target)
        if args.engine == "auto":
            order = tuple(x.strip() for x in args.auto_order.split(",") if x.strip())
            return scrape_with_fallback(target, builders, order=order)
        engine = builders[args.engine]()
        if args.engine == "playwright":
            engine = _apply_pw_opts(engine)
        return engine.get(target), None

    def _playwright_fetch(target: str):
        settle = max(int(getattr(args, "settle_ms", 5000) or 5000), 5_000)
        if opts.get("settle_ms"):
            settle = max(settle, int(opts["settle_ms"]))
        from engines.playwright_engine.scraper import PlaywrightConfig, PlaywrightEngine

        proxy = getattr(args, "proxy", None) or os.getenv("PROXY_URL")
        if "playwright" in builders:
            try:
                engine = _apply_pw_opts(builders["playwright"]())
            except Exception:  # noqa: BLE001
                engine = PlaywrightEngine(
                    PlaywrightConfig(
                        headless=not getattr(args, "headed", False),
                        timeout_ms=int(getattr(args, "timeout_ms", 60_000) or 60_000),
                        settle_ms=settle,
                        proxy=proxy,
                        max_retries=int(getattr(args, "retries", 2) or 2),
                        wait_selector=opts.get("wait_selector"),
                        click_selector=opts.get("click_selector"),
                        scroll_rounds=int(opts.get("scroll_rounds") or 0),
                        wait_human_seconds=int(getattr(args, "wait_human_seconds", 0) or 0),
                        user_data_dir=getattr(args, "browser_profile", None) or None,
                    )
                )
        else:
            engine = PlaywrightEngine(
                PlaywrightConfig(
                    headless=not getattr(args, "headed", False),
                    timeout_ms=int(getattr(args, "timeout_ms", 60_000) or 60_000),
                    settle_ms=settle,
                    proxy=proxy,
                    max_retries=int(getattr(args, "retries", 2) or 2),
                    wait_selector=opts.get("wait_selector"),
                    click_selector=opts.get("click_selector"),
                    scroll_rounds=int(opts.get("scroll_rounds") or 0),
                    wait_human_seconds=int(getattr(args, "wait_human_seconds", 0) or 0),
                    user_data_dir=getattr(args, "browser_profile", None) or None,
                )
            )
        return engine.get(target), None

    def _enrich(result, meta: dict) -> None:
        # Always compute text from clean page HTML (never from our appendix).
        from shared.page_text import strip_readable_appendix

        result.html = strip_readable_appendix(result.html)
        text = visible_text(result.html)
        title = None
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(result.html or "", "lxml")
            if soup.title and soup.title.string:
                title = soup.title.string.strip()
        except Exception:  # noqa: BLE001
            title = None
        meta["page_text"] = text
        meta["page_text_length"] = len(text)
        if title:
            meta["page_title"] = title
        # Keep result.html CLEAN for extract/CSV. Appendix is applied only when saving.
        meta["_readable_html"] = with_readable_appendix(
            result.html,
            page_text=text,
            title=title,
            providers=meta.get("providers") or [],
            adapter_label=meta.get("adapter_label"),
        )
        meta["html_length"] = len(result.html or "")

    if adapted is None:
        result, attempts = _normal_fetch(url)
        meta: dict[str, Any] = {
            "site_adapter": "generic_page",
            "adapter_label": "Universal page harvest",
        }
        used = {k: v for k, v in opts.items() if v not in (None, 0, False, "")}
        if used:
            meta["generic_options"] = used
        return result, attempts, meta

    adapter_result, _, meta = adapted
    meta = dict(meta or {})

    if not harvest_page:
        meta["page_harvest"] = False
        _enrich(adapter_result, meta)
        return adapter_result, None, meta

    harvest_url = url
    adapter = match_adapter(url)
    if adapter and getattr(adapter, "id", "") != "generic_page":
        harvest_url = adapter.normalize_url(url)

    # Prefer Playwright for adapter landing pages (Care Compare / NPPES are SPAs).
    page_result = None
    attempts = None
    pw = _playwright_fetch(harvest_url)
    if pw is not None:
        page_result, attempts = pw
        meta["page_harvest_via"] = "playwright"

    # Fall back / escalate if Playwright missing or still shell-only
    if page_result is None or not html_has_visible_text(page_result.html, min_chars=300):
        fallback, fb_attempts = _normal_fetch(harvest_url)
        if page_result is None:
            page_result, attempts = fallback, fb_attempts
            meta["page_harvest_via"] = page_result.engine
        elif html_has_visible_text(fallback.html, min_chars=300):
            page_result, attempts = fallback, fb_attempts
            meta["page_harvest_via"] = page_result.engine
        elif not html_has_visible_text(page_result.html, min_chars=300):
            # Keep playwright HTML even if thin; enrichment adds adapter text
            meta["page_harvest_via"] = getattr(page_result, "engine", "playwright")

    # If adapter already had rich non-stub HTML and page is still weak, keep adapter HTML
    rich_adapter_html = bool(
        adapter_result.html
        and len(adapter_result.html) > 5_000
        and not (adapter_result.engine or "").startswith("adapter:")
        and html_has_visible_text(adapter_result.html, min_chars=300)
    )
    if rich_adapter_html and not html_has_visible_text(
        page_result.html if page_result else "", min_chars=300
    ):
        page_result = adapter_result
        attempts = None
        meta["page_harvest"] = "from_adapter"
        meta["page_engine"] = adapter_result.engine
    else:
        meta["page_harvest"] = True
        meta["page_engine"] = page_result.engine if page_result else None
        meta["adapter_engine"] = adapter_result.engine
        meta["page_status_code"] = page_result.status_code if page_result else None
        meta["page_blocked"] = page_result.blocked if page_result else None

    if page_result is None:
        meta["page_harvest_error"] = "page harvest produced no result"
        _enrich(adapter_result, meta)
        return adapter_result, None, meta

    if page_result.blocked and rich_adapter_html:
        meta["page_harvest_error"] = page_result.error or "page harvest blocked"
        _enrich(adapter_result, meta)
        return adapter_result, attempts, meta

    page_result.elapsed_seconds = round(
        float(page_result.elapsed_seconds or 0)
        + float(adapter_result.elapsed_seconds or 0),
        3,
    )
    _enrich(page_result, meta)
    return page_result, attempts, meta


def expand_urls_with_sitemap(args: argparse.Namespace, urls: list[str]) -> tuple[list[str], dict]:
    """
    Expand targets via sitemap when appropriate.
    Returns (final_urls, discovery_meta).
    """
    provided = list(args.sitemap_url or [])
    files = [Path(p) for p in (args.sitemap_file or [])]
    meta: dict[str, Any] = {"expansions": []}

    # Explicit sitemaps/files: use first seed for context, ignore page list expansion rules
    if provided or files:
        seed = urls[0] if urls else (provided[0] if provided else "https://example.com")
        discovered = resolve_crawl_urls(
            seed,
            provided_sitemaps=provided,
            uploaded_files=files,
            auto_discover=False,
            proxy=args.proxy or os.getenv("PROXY_URL"),
            timeout=args.timeout,
            max_urls=args.max_urls,
            max_sitemaps=args.max_sitemaps,
        )
        meta["expansions"].append(
            {
                "seed": seed,
                "mode": discovered.mode,
                "sitemaps": discovered.sitemap_urls,
                "sources": discovered.sources_used,
                "errors": discovered.errors,
                "page_count": len(discovered.page_urls),
            }
        )
        final = discovered.page_urls or urls
        return final[: args.max_urls], meta

    # Decide per URL whether to auto-crawl sitemap
    final: list[str] = []
    for url in urls:
        want_sitemap = args.sitemap
        if want_sitemap is None:
            want_sitemap = is_site_root(url) and not args.batch

        if not want_sitemap:
            if url not in final:
                final.append(url)
            continue

        discovered = resolve_crawl_urls(
            url,
            provided_sitemaps=None,
            uploaded_files=None,
            auto_discover=True,
            proxy=args.proxy or os.getenv("PROXY_URL"),
            timeout=args.timeout,
            max_urls=args.max_urls,
            max_sitemaps=args.max_sitemaps,
        )
        meta["expansions"].append(
            {
                "seed": url,
                "mode": discovered.mode,
                "sitemaps": discovered.sitemap_urls,
                "sources": discovered.sources_used,
                "errors": discovered.errors,
                "page_count": len(discovered.page_urls),
            }
        )
        for page in discovered.page_urls:
            if page not in final:
                final.append(page)
            if len(final) >= args.max_urls:
                break
        if len(final) >= args.max_urls:
            break

    return final[: args.max_urls], meta


def main() -> int:
    load_dotenv()
    args = parse_args()
    # Convenience: --profile doordash implies structured extraction
    if args.profile != "generic" and not args.structured:
        args.structured = True
    if args.csv and not args.structured:
        args.structured = True

    seed_urls = load_urls(args.target, args.batch)
    from shared.site_adapters import match_adapter, params_from_cfg

    adapter_params = params_from_cfg(vars(args))
    active = None
    for u in seed_urls:
        cand = match_adapter(u)
        if cand and cand.is_ready(adapter_params):
            active = cand
            break
    if active and getattr(active, "id", "") != "generic_page":
        args.sitemap = False
        seed_urls = [active.normalize_url(u) if active.matches(u) else u for u in seed_urls]
        print(f"Site adapter: {active.name}")
    urls, sitemap_meta = expand_urls_with_sitemap(args, seed_urls)

    builders = engine_builders(args)
    run_stamp = new_run_stamp()
    custom_out = Path(args.output_dir) if args.output_dir else None
    limiter = RateLimiter(
        requests_per_minute=args.rpm,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
    )

    print(f"Using engine: {args.engine}")
    print(
        f"Output root:  {custom_out or Path('output') / args.engine}"
        + (" (custom)" if custom_out else " / <site-host>/<timestamp>/")
    )
    print(f"Run stamp:    {run_stamp}")
    if args.rpm:
        print(f"Rate limit:   {args.rpm} req/min")
    print(f"Seed URL(s):  {len(seed_urls)}")
    print(f"Crawl URLs:   {len(urls)}")
    for exp in sitemap_meta.get("expansions", []):
        print(
            f"Sitemap mode: {exp.get('mode')} · "
            f"sitemaps={len(exp.get('sitemaps') or [])} · "
            f"pages={exp.get('page_count')}"
        )
        for err in (exp.get("errors") or [])[:5]:
            print(f"  sitemap note: {err}")

    discovery_payload = {
        "seeds": seed_urls,
        **sitemap_meta,
        "final_urls": urls,
        "run_stamp": run_stamp,
    }

    # Accumulators per site folder
    by_site: dict[str, dict[str, list]] = {}

    if active:
        print(f"Adapter params ready for {active.name}")

    from collections import deque

    from shared.site_crawl import normalize_page_url, same_site_page_urls

    crawl_depth = max(1, int(getattr(args, "crawl_depth", 3) or 3))
    follow_links = not bool(getattr(args, "no_follow_links", False)) and not active
    paginate = bool(getattr(args, "paginate", True))
    max_pages = max(0, int(getattr(args, "max_pages", 20) or 0))
    pagination_selector = getattr(args, "pagination_selector", None)
    pages_paginated = 0
    queue: deque[tuple[str, int]] = deque((u, 0) for u in urls)
    seen_pages = {normalize_page_url(u) or u for u in urls}
    i = 0
    while queue and i < args.max_urls:
        url, depth = queue.popleft()
        i += 1
        print(f"\n[{i}] d{depth} Scraping {url}")
        limiter.wait()
        result, attempts, dentist_meta = scrape_one(args, url, builders)
        payload = build_payload(args, result, attempts)
        if dentist_meta:
            payload = merge_adapter_meta(payload, dentist_meta)
        print_summary(payload)

        slug = site_slug(result.url or url)
        if custom_out:
            out_dir = custom_out / slug / run_stamp
        else:
            out_dir = default_output_dir(
                args.engine, result.url or url, run_stamp=run_stamp
            )
        out_dir.mkdir(parents=True, exist_ok=True)
        if not (out_dir / "sitemap_discovery.json").exists():
            (out_dir / "sitemap_discovery.json").write_text(
                json.dumps(discovery_payload, indent=2),
                encoding="utf-8",
            )
        bucket = by_site.setdefault(slug, {"rows": [], "meta": [], "dir": out_dir})
        bucket["dir"] = out_dir
        bucket["meta"].append(payload)
        if args.structured:
            bucket["rows"].append(payload)

        page = safe_page_stem(result.url or url)
        stem = f"{i:03d}_{page}" if args.max_urls > 1 else page
        print(f"Saving under: {out_dir}")
        save_result(
            out_dir,
            stem,
            payload,
            result,
            extra_html=args.save_html if len(urls) == 1 else None,
            extra_json=args.save_json if len(urls) == 1 else None,
            write_csv=args.csv,
        )
        if dentist_meta and dentist_meta.get("providers") is not None:
            from engines.playwright_engine.dentist_search import (
                save_providers_csv,
                save_providers_json,
            )

            providers = dentist_meta.get("providers") or []
            prov_json = save_providers_json(
                out_dir / f"{stem}.providers.json",
                {
                    "url": payload.get("url"),
                    "form": dentist_meta.get("dentist_form"),
                    "code": dentist_meta.get("dentist_code"),
                    "message": dentist_meta.get("dentist_message"),
                    "total": dentist_meta.get("dentist_total"),
                    "returned": len(providers),
                    "providers": providers,
                },
            )
            print(f"Providers JSON: {prov_json}")
            if args.csv or providers:
                prov_csv = save_providers_csv(out_dir / f"{stem}.providers.csv", providers)
                print(f"Providers CSV:  {prov_csv}")
        if (
            paginate
            and pages_paginated < max_pages
            and len(seen_pages) < args.max_urls
            and not payload.get("blocked")
        ):
            from shared.pagination import find_next_page_url

            next_url = find_next_page_url(
                getattr(result, "html", "") or "",
                result.url or url,
                selector=pagination_selector,
            )
            if next_url:
                key = normalize_page_url(next_url) or next_url
                if key not in seen_pages:
                    seen_pages.add(key)
                    pages_paginated += 1
                    print(f"  Pagination: next page -> {next_url}")
                    # Same depth: continuing a listing isn't a new link hop.
                    queue.appendleft((next_url, depth))

        if (
            follow_links
            and depth + 1 < crawl_depth
            and not payload.get("blocked")
        ):
            for link in same_site_page_urls(
                getattr(result, "html", "") or "",
                result.url or url,
                limit=args.max_urls,
            ):
                key = normalize_page_url(link) or link
                if key not in seen_pages and len(seen_pages) < args.max_urls:
                    seen_pages.add(key)
                    queue.append((link, depth + 1))
        if args.stop_on_block and payload.get("blocked"):
            print("Stopping early due to block.")
            break

    all_meta: list[dict] = []
    for slug, bucket in by_site.items():
        out_dir = Path(bucket["dir"])
        rows = bucket["rows"]
        meta = bucket["meta"]
        all_meta.extend(meta)
        if len(meta) > 1:
            summary = out_dir / "batch_summary.json"
            summary.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            print(f"\nBatch summary ({slug}): {summary}")
            if args.structured:
                save_structured_json(out_dir / "structured.json", rows)
                print(f"Structured JSON: {out_dir / 'structured.json'}")
            if args.csv:
                csv_all = save_structured_csv(out_dir / "structured.csv", rows or meta)
                print(f"Structured CSV:  {csv_all}")

    blocked = sum(1 for r in all_meta if r.get("blocked"))
    return 1 if all_meta and blocked == len(all_meta) else 0


if __name__ == "__main__":
    sys.exit(main())
