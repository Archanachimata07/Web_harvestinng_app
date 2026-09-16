"""
Streamlit UI for the Cloudflare scraping toolkit.

Run:
  streamlit run app.py
"""

from __future__ import annotations

import copy
import json
import os
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor
from concurrent.futures import wait as futures_wait
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from main import (
    ENGINES,
    build_payload,
    engine_builders,
    save_result,
    scrape_one,
)
from shared.agent_crawler import merge_plan_into_cfg, plan_crawl
from shared.agent_prompts import (
    get_active_id,
    import_prompt_bytes,
    list_versions,
    read_prompt,
    save_new_version,
    set_active,
    update_version,
)
from shared.extract import PROFILES, available_profiles, flatten_for_csv
from shared.llm_client import DEFAULT_MODELS, MODEL_CHOICES, PROVIDERS, resolve_api_key
from shared.metadata_extract import (
    load_profile,
    profile_fields_to_rows,
    rows_to_profile_fields,
    save_profile,
    validate_profile,
)
from shared.rate_limit import RateLimiter
from shared.result import (
    default_output_dir,
    is_run_stamp,
    new_run_stamp,
    safe_page_stem,
    site_slug,
)
from shared.sitemap import is_site_root, resolve_crawl_urls
from shared.ui_help import HELP_SECTIONS, PARAM_HELP, short

ROOT = Path(__file__).resolve().parent
OUTPUT_ROOT = ROOT / "output"
ENGINE_FOLDERS = ("auto", "cloudscraper", "playwright", "flaresolverr")

st.set_page_config(
    page_title="Web Harvesting App",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded",
)

load_dotenv()


def inject_ui_theme() -> None:
    """Inject CSS into the parent page without rendering it as visible text.

    Streamlit often strips <style> from st.markdown, which leaves raw CSS on screen.
    """
    import streamlit.components.v1 as components

    css = r"""
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Source+Sans+3:wght@400;550;650;700&display=swap');
:root {
  --ink: #1a2332;
  --muted: #4a5a6a;
  --card: #ffffff;
  --accent: #0b6e4f;
  --accent-dark: #08553c;
  --sidebar-bg: #f4f7f5;
  --sidebar-ink: #1a2332;
  --sidebar-muted: #4d5f6d;
  --border: #c9d4ce;
}
html, body, [class*="css"] {
  font-family: "Source Sans 3", "Segoe UI", sans-serif;
  color: var(--ink);
}
h1, h2, h3, .hero-title {
  font-family: "Fraunces", Georgia, serif !important;
  letter-spacing: -0.02em;
  color: var(--ink) !important;
}
.stApp {
  background: linear-gradient(180deg, #e8eee9 0%, #f5f3ee 40%, #f7f6f2 100%);
}
section[data-testid="stSidebar"] {
  background: var(--sidebar-bg) !important;
  border-right: 1px solid var(--border);
}
section[data-testid="stSidebar"],
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] li,
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] .stMarkdown {
  color: var(--sidebar-ink) !important;
}
section[data-testid="stSidebar"] .stCaption,
section[data-testid="stSidebar"] small,
section[data-testid="stSidebar"] [data-testid="stCaption"] {
  color: var(--sidebar-muted) !important;
}
section[data-testid="stSidebar"] input,
section[data-testid="stSidebar"] textarea {
  background: #ffffff !important;
  color: #1a2332 !important;
  border: 1px solid var(--border) !important;
  caret-color: #1a2332 !important;
}
section[data-testid="stSidebar"] input::placeholder,
section[data-testid="stSidebar"] textarea::placeholder {
  color: #6a7a88 !important;
  opacity: 1 !important;
}
section[data-testid="stSidebar"] [data-baseweb="select"] > div,
section[data-testid="stSidebar"] [data-baseweb="base-input"] {
  background: #ffffff !important;
  color: #1a2332 !important;
  border-color: var(--border) !important;
}
section[data-testid="stSidebar"] [data-baseweb="select"] span,
section[data-testid="stSidebar"] [data-baseweb="select"] div {
  color: #1a2332 !important;
}
section[data-testid="stSidebar"] code,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] code {
  background: #e2ebe6 !important;
  color: #0b3d2e !important;
  border: 1px solid #b7c9bf !important;
  padding: 0.1rem 0.35rem;
  border-radius: 6px;
}
section[data-testid="stSidebar"] .stCheckbox label span {
  color: var(--sidebar-ink) !important;
}
div[data-baseweb="popover"] li,
div[data-baseweb="menu"] li,
ul[role="listbox"] li {
  color: #1a2332 !important;
  background: #ffffff !important;
}
div[data-baseweb="popover"] li:hover,
ul[role="listbox"] li:hover {
  background: #e8f2ec !important;
}
@keyframes heroIn {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: none; }
}
@keyframes pillPop {
  from { opacity: 0; transform: scale(0.92); }
  to { opacity: 1; transform: none; }
}
.hero {
  padding: 1.35rem 1.6rem 1.45rem;
  border-radius: 16px;
  background: #ffffff;
  border: 1px solid var(--border);
  box-shadow: 0 12px 28px rgba(26, 35, 50, 0.06);
  margin-bottom: 1rem;
  animation: heroIn 0.55s ease-out both;
}
.hero-title {
  font-size: 2.1rem;
  margin: 0 0 0.4rem 0;
  color: var(--ink) !important;
}
.hero-sub {
  margin: 0;
  color: var(--muted);
  font-size: 1.05rem;
  max-width: 48rem;
  line-height: 1.45;
}
.hero-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-top: 0.95rem;
}
.pill {
  display: inline-flex;
  align-items: center;
  padding: 0.3rem 0.75rem;
  border-radius: 999px;
  background: #e5f3ec;
  color: #0b3d2e;
  font-size: 0.84rem;
  font-weight: 650;
  border: 1px solid #9ec9b5;
  animation: pillPop 0.45s ease-out both;
  transition: transform 0.15s ease, box-shadow 0.15s ease, background 0.15s ease;
}
.pill:nth-child(2) { animation-delay: 0.06s; }
.pill:nth-child(3) { animation-delay: 0.12s; }
.pill:nth-child(4) { animation-delay: 0.18s; }
.pill:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 12px rgba(11, 110, 79, 0.15);
  background: #d7eee3;
}
div[data-testid="stTabs"] button[role="tab"] {
  font-weight: 650;
  color: var(--ink) !important;
  transition: color 0.15s ease, border-color 0.15s ease, transform 0.12s ease;
}
div[data-testid="stTabs"] button[role="tab"]:hover {
  transform: translateY(-1px);
}
div[data-testid="stMetric"] {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 0.65rem 0.85rem;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}
div[data-testid="stMetric"]:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 18px rgba(26, 35, 50, 0.08);
}
div[data-testid="stMetric"] label,
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
  color: var(--ink) !important;
}
.stButton > button {
  transition: transform 0.12s ease, box-shadow 0.15s ease, background 0.15s ease !important;
}
.stButton > button:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 14px rgba(26, 35, 50, 0.12);
}
.stButton > button[kind="primary"] {
  background: var(--accent) !important;
  color: #ffffff !important;
  border: none !important;
  font-weight: 650 !important;
}
.stButton > button[kind="primary"]:hover {
  background: var(--accent-dark) !important;
  color: #ffffff !important;
  box-shadow: 0 8px 18px rgba(11, 110, 79, 0.28);
}
.stAlert { border-radius: 10px !important; }
/* Hide zero-size theme injector iframe */
iframe[height="0"],
iframe[style*="height: 0"] {
  display: none !important;
  position: absolute !important;
}
.action-hint {
  color: var(--muted);
  font-size: 0.9rem;
  margin: 0.15rem 0 0.55rem;
}
"""
    # Escape for JS template literal
    css_js = css.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${")
    components.html(
        f"""
<script>
(function () {{
  const doc = window.parent.document;
  const id = "web-harvesting-theme";
  const old = doc.getElementById(id);
  if (old) old.remove();
  const style = doc.createElement("style");
  style.id = id;
  style.textContent = `{css_js}`;
  doc.head.appendChild(style);
}})();
</script>
        """,
        height=0,
        width=0,
    )


def render_hero() -> None:
    st.markdown(
        """
<div class="hero">
  <h1 class="hero-title">Web Harvesting App</h1>
  <p class="hero-sub">
    Crawl protected pages, plan runs with an LLM agent, extract per-site fields,
    and browse results grouped by engine and website.
  </p>
  <div class="hero-pills">
    <span class="pill">Engines · auto / playwright</span>
    <span class="pill">Agent crawl plans</span>
    <span class="pill">Profiles per site</span>
    <span class="pill">output/&lt;engine&gt;/&lt;host&gt;/&lt;timestamp&gt;/</span>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )


def list_site_folders(engine: str) -> list[Path]:
    folder = OUTPUT_ROOT / engine
    if not folder.exists():
        return []
    sites = sorted(
        [p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("_")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return sites


def list_run_folders(site_dir: Path) -> list[Path]:
    """Timestamp folders under output/<engine>/<host>/, newest first."""
    if not site_dir.exists():
        return []
    runs = [
        p
        for p in site_dir.iterdir()
        if p.is_dir() and is_run_stamp(p.name)
    ]
    return sorted(runs, key=lambda p: p.name, reverse=True)


def list_result_files(
    engine: str,
    site: str | None = None,
    run: str | None = None,
) -> list[Path]:
    """
    List scrape JSON files.
    - site + run: that timestamp folder
    - site only: all timestamp folders + legacy files directly in the site folder
    - neither: all sites
    """
    skip = {
        "batch_summary.json",
        "structured.json",
        "sitemap_discovery.json",
    }
    folder = OUTPUT_ROOT / engine
    if not folder.exists():
        return []

    def _collect(dir_path: Path) -> list[Path]:
        if not dir_path.exists():
            return []
        return sorted(
            [
                p
                for p in dir_path.glob("*.json")
                if p.name not in skip and not p.name.endswith(".providers.json")
            ],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

    if site:
        site_dir = folder / site
        if run and run != "(all runs)":
            return _collect(site_dir / run)
        files: list[Path] = []
        for run_dir in list_run_folders(site_dir):
            files.extend(_collect(run_dir))
        files.extend(_collect(site_dir))
        return files

    files = []
    for site_dir in list_site_folders(engine):
        for run_dir in list_run_folders(site_dir):
            files.extend(_collect(run_dir))
        files.extend(_collect(site_dir))
    files.extend(_collect(folder))
    seen: set[str] = set()
    out: list[Path] = []
    for p in files:
        key = str(p.resolve())
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Failed to read JSON: {exc}"}


def build_args_from_ui(cfg: dict[str, Any]) -> SimpleNamespace:
    headers = []
    raw_headers = (cfg.get("headers_text") or "").strip()
    if raw_headers:
        for line in raw_headers.splitlines():
            line = line.strip()
            if line:
                headers.append(line)

    return SimpleNamespace(
        engine=cfg["engine"],
        target=cfg["urls"][0] if cfg["urls"] else "",
        batch=len(cfg["urls"]) > 1,
        selector=cfg["selector"] or None,
        extract_links=cfg["extract_links"],
        structured=cfg["structured"],
        profile=cfg["profile"],
        csv=cfg["write_csv"],
        output_dir=cfg["output_dir"] or None,
        save_html=None,
        save_json=None,
        stop_on_block=cfg["stop_on_block"],
        proxy=cfg["proxy"] or None,
        header=headers,
        rpm=cfg["rpm"],
        min_delay=cfg["min_delay"],
        max_delay=cfg["max_delay"],
        browser=cfg["browser"],
        platform=cfg["platform"],
        delay=cfg["delay"],
        retries=cfg["retries"],
        timeout=cfg["timeout"],
        interpreter=cfg["interpreter"] or None,
        captcha_provider=cfg["captcha_provider"] or None,
        captcha_api_key=cfg["captcha_api_key"] or None,
        debug=cfg["debug"],
        headed=cfg["headed"],
        wait_human_seconds=int(cfg.get("wait_human_seconds") or 0),
        browser_profile=(cfg.get("browser_profile") or None) or None,
        settle_ms=cfg["settle_ms"],
        timeout_ms=cfg["timeout_ms"],
        flaresolverr_url=cfg["flaresolverr_url"] or None,
        auto_order=cfg["auto_order"],
        dentist_state=(cfg.get("dentist_state") or None) or None,
        dentist_location=(cfg.get("dentist_location") or None) or None,
        dentist_plan=(cfg.get("dentist_plan") or None) or None,
        dentist_radius=(cfg.get("dentist_radius") or None) or None,
        medicare_state=(cfg.get("medicare_state") or None) or None,
        medicare_city=(cfg.get("medicare_city") or None) or None,
        medicare_limit=(cfg.get("medicare_limit") or None) or None,
        nppes_state=(cfg.get("nppes_state") or None) or None,
        nppes_city=(cfg.get("nppes_city") or None) or None,
        nppes_postal_code=(cfg.get("nppes_postal_code") or None) or None,
        nppes_taxonomy=(cfg.get("nppes_taxonomy") or None) or None,
        nppes_limit=(cfg.get("nppes_limit") or None) or None,
        generic_wait_selector=(cfg.get("generic_wait_selector") or None) or None,
        generic_click_selector=(cfg.get("generic_click_selector") or None) or None,
        generic_scroll_rounds=(cfg.get("generic_scroll_rounds") or None) or None,
        generic_settle_ms=(cfg.get("generic_settle_ms") or None) or None,
        generic_force_playwright=(cfg.get("generic_force_playwright") or None) or None,
        adapter_page_harvest=bool(cfg.get("adapter_page_harvest", True)),
        use_discovered_form=bool(cfg.get("use_discovered_form")),
        discovered_form=cfg.get("discovered_form"),
        discovered_form_values=cfg.get("discovered_form_values") or {},
        discovered_form_submit=bool(cfg.get("discovered_form_submit", True)),
        discovered_form_url=(cfg.get("discovered_form_url") or None) or None,
        cdp_port=cfg.get("cdp_port"),
        expand_seeds=cfg.get("expand_seeds") or "",
        expand_form_lists=bool(cfg.get("expand_form_lists", True)),
        follow_links=bool(cfg.get("follow_links", True)),
        crawl_depth=int(cfg.get("crawl_depth") or 3),
        verify_browser=cfg.get("verify_browser") or "edge",
        autofill_address=cfg.get("autofill_address") or "",
        autofill_city=cfg.get("autofill_city") or "",
        autofill_zip=cfg.get("autofill_zip") or "",
        autofill_email=cfg.get("autofill_email") or "",
        autofill_search=cfg.get("autofill_search") or "",
        autofill_submit=bool(cfg.get("autofill_submit", True)),
    )


def run_scrape(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    args = build_args_from_ui(cfg)
    # Human bot-check only works in a real Playwright window — not FlareSolverr/auto fallback.
    if int(getattr(args, "wait_human_seconds", 0) or 0) > 0:
        args.headed = True
        if args.engine in ("auto", "flaresolverr", "cloudscraper"):
            args.engine = "playwright"
    # Keep user's structured toggle. CSV works either way (flatten includes page_text).
    if args.profile != "generic" and not args.structured:
        args.structured = True

    seed_urls = cfg["urls"]
    if not seed_urls:
        raise ValueError("Add at least one URL")

    from shared.site_adapters import match_adapter, params_from_cfg

    adapter_params = params_from_cfg(cfg)
    active_adapter = None
    for u in seed_urls:
        cand = match_adapter(u)
        if cand and cand.is_ready(adapter_params) and getattr(cand, "id", "") != "generic_page":
            active_adapter = cand
            break

    # One-click: open verified Edge/Chrome if needed (no Discover button).
    if not active_adapter and args.engine != "flaresolverr":
        from shared.chrome_cdp import cdp_ready, launch_and_wait_for_discovery

        port = getattr(args, "cdp_port", None) or cfg.get("cdp_port")
        if not (port and cdp_ready(int(port))):
            profile = cfg.get("browser_profile") or str(
                Path("output") / ".browser_profiles" / "default"
            )
            prefer = cfg.get("verify_browser") or "edge"
            with st.status(
                "Opening browser and waiting until the site is ready…",
                expanded=True,
            ) as boot:
                boot.write(
                    "If **Verify you are human** appears, click it in that window. "
                    "Scrape continues automatically after the page loads."
                )
                launched, page_info = launch_and_wait_for_discovery(
                    seed_urls[0],
                    user_data_dir=profile,
                    prefer=str(prefer),
                    timeout_seconds=int(cfg.get("verify_wait_secs") or 180),
                )
                st.session_state["cdp_launch"] = launched
                if not launched.get("ok"):
                    boot.update(label="Could not open verification browser", state="error")
                    raise RuntimeError(launched.get("message") or "Failed to open browser")
                args.cdp_port = int(launched["port"])
                cfg["cdp_port"] = args.cdp_port
                ready = bool(page_info.get("verified"))
                boot.update(
                    label=(
                        f"Browser ready on port {args.cdp_port}"
                        if ready
                        else f"Browser open on port {args.cdp_port} (pass Verify if still showing)"
                    ),
                    state="complete" if ready else "running",
                )
        else:
            args.cdp_port = int(port)

    if active_adapter:
        seed_urls = [
            active_adapter.normalize_url(u) if active_adapter.matches(u) else u
            for u in seed_urls
        ]
        cfg = {**cfg, "force_page_only": True, "crawl_sitemap": False}

    provided = [u.strip() for u in (cfg.get("sitemap_urls") or []) if u.strip()]
    uploaded = cfg.get("sitemap_files") or []
    crawl_sitemap = False if active_adapter else cfg.get("crawl_sitemap", True)
    follow_links = bool(cfg.get("follow_links", True)) and not cfg.get("force_page_only")
    crawl_depth = max(1, int(cfg.get("crawl_depth") or 3))
    max_urls = int(cfg.get("max_urls") or 50)
    paginate = bool(cfg.get("paginate", True)) and not cfg.get("force_page_only")
    max_pages = max(0, int(cfg.get("max_pages") or 20))
    pagination_selector = cfg.get("pagination_selector") or None
    pages_paginated = 0

    sitemap_fetch = None
    if getattr(args, "cdp_port", None):
        from shared.chrome_cdp import cdp_fallback_fetch

        port = int(args.cdp_port)

        def sitemap_fetch(u: str, _port: int = port) -> tuple[int, str, bytes]:
            return cdp_fallback_fetch(
                u, port=_port, timeout=args.timeout, proxy=args.proxy
            )

    final_urls: list[str] = []
    discovery_meta: dict[str, Any] = {"expansions": []}

    if provided or uploaded:
        discovered = resolve_crawl_urls(
            seed_urls[0],
            provided_sitemaps=provided,
            uploaded_files=uploaded,
            auto_discover=False,
            fetch=sitemap_fetch,
            proxy=args.proxy,
            timeout=args.timeout,
            max_urls=max_urls,
            max_sitemaps=int(cfg.get("max_sitemaps") or 30),
        )
        discovery_meta["expansions"].append(
            {
                "seed": seed_urls[0],
                "mode": discovered.mode,
                "sitemaps": discovered.sitemap_urls,
                "sources": discovered.sources_used,
                "errors": discovered.errors,
                "page_count": len(discovered.page_urls),
            }
        )
        final_urls = discovered.page_urls or seed_urls
    else:
        for url in seed_urls:
            use_sm = crawl_sitemap and (is_site_root(url) or cfg.get("force_sitemap"))
            if cfg.get("force_page_only"):
                use_sm = False
            if not use_sm:
                if url not in final_urls:
                    final_urls.append(url)
                continue
            discovered = resolve_crawl_urls(
                url,
                auto_discover=True,
                fetch=sitemap_fetch,
                proxy=args.proxy,
                timeout=args.timeout,
                max_urls=max_urls,
                max_sitemaps=int(cfg.get("max_sitemaps") or 30),
            )
            discovery_meta["expansions"].append(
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
                if page not in final_urls:
                    final_urls.append(page)
                if len(final_urls) >= max_urls:
                    break
            if len(final_urls) >= max_urls:
                break

    if not final_urls:
        final_urls = list(seed_urls)
    final_urls = final_urls[:max_urls]
    list_expand_meta: dict[str, Any] = {}
    if (
        not cfg.get("force_page_only")
        and cfg.get("expand_form_lists")
        and getattr(args, "cdp_port", None)
    ):
        from shared.list_expand import expand_jobs_via_cdp, parse_seeds
        from shared.site_crawl import merge_urls

        seeds = parse_seeds(cfg.get("expand_seeds") or "", fallback_defaults=False)
        home = seed_urls[0]
        from shared.site_values import tokens_from_urls

        site_tokens = tokens_from_urls(
            list(final_urls)
            + [u for exp in discovery_meta.get("expansions") or [] for u in (exp.get("sitemaps") or [])],
            limit=max_urls,
        )
        with st.status("Reading the live page (links, forms, selects)…", expanded=True) as exp_st:
            if site_tokens:
                exp_st.write(
                    "Places from the site’s own URLs/sitemaps: "
                    + ", ".join(site_tokens[:8])
                    + ("…" if len(site_tokens) > 8 else "")
                )
            llm_cfg = None
            if cfg.get("llm_api_key") or cfg.get("llm_provider"):
                from shared.llm_client import resolve_api_key

                key = resolve_api_key(
                    cfg.get("llm_provider") or "anthropic",
                    cfg.get("llm_api_key"),
                )
                if key:
                    llm_cfg = {
                        "provider": cfg.get("llm_provider") or "anthropic",
                        "api_key": key,
                        "model": cfg.get("llm_model") or "",
                    }
            list_expand_meta = expand_jobs_via_cdp(
                home,
                port=int(args.cdp_port),
                seeds=seeds,
                max_items=max_urls,
                site_tokens=site_tokens,
                llm=llm_cfg,
            )
            live_links = list_expand_meta.get("links") or []
            exp_st.write(f"Same-site links on homepage: {len(live_links)}")
            for name, opts in (list_expand_meta.get("selects") or {}).items():
                exp_st.write(f"Select **{name}**: {len(opts)} options")
            addrs = list_expand_meta.get("addresses") or []
            if addrs:
                exp_st.write(f"Site autocomplete suggestions: {len(addrs)}")
            ctx = list_expand_meta.get("context_jobs") or []
            if ctx:
                exp_st.write(
                    "Text-box values from page context: "
                    + ", ".join(str(j.get("value")) for j in ctx[:6])
                )
            if follow_links and live_links:
                final_urls = merge_urls(final_urls, live_links, max_urls=max_urls)
            n_sel = len(list_expand_meta.get("select_jobs") or [])
            exp_st.update(
                label=f"Queue so far: {len(final_urls)} URL(s) · {n_sel} select value(s)",
                state="complete",
            )
            for err in (list_expand_meta.get("errors") or [])[:4]:
                exp_st.write(err)

    from collections import deque

    from shared.site_crawl import normalize_page_url, same_site_page_urls

    jobs: deque[dict[str, Any]] = deque()
    seen_jobs: set[tuple[str, str]] = set()

    def _enqueue(
        url: str,
        depth: int,
        address: str | None = None,
        choice: dict | None = None,
        front: bool = False,
    ) -> None:
        if len(seen_jobs) >= max_urls:
            return
        choice_key = ""
        if choice:
            choice_key = f"{choice.get('kind')}:{choice.get('name')}:{choice.get('value')}"
        key = (normalize_page_url(url) or url, address or "", choice_key)
        if key in seen_jobs:
            return
        seen_jobs.add(key)
        job = {"url": url, "depth": depth, "address": address, "choice": choice}
        if front:
            jobs.appendleft(job)
        else:
            jobs.append(job)

    for u in final_urls:
        _enqueue(u, 0)
    for addr in (list_expand_meta.get("addresses") or []):
        _enqueue(
            seed_urls[0],
            0,
            addr,
            {"kind": "text", "value": addr, "label": addr},
        )
    for ctx in (list_expand_meta.get("context_jobs") or []):
        _enqueue(
            seed_urls[0],
            0,
            None,
            {
                "kind": "text",
                "name": ctx.get("name"),
                "css": ctx.get("css"),
                "value": ctx.get("value"),
                "label": ctx.get("label") or ctx.get("value"),
            },
        )
    for sel in (list_expand_meta.get("select_jobs") or []):
        _enqueue(
            seed_urls[0],
            0,
            None,
            {
                "kind": "select",
                "name": sel.get("name"),
                "css": sel.get("css"),
                "value": sel.get("value"),
                "label": sel.get("label"),
            },
        )

    st.session_state["sitemap_discovery"] = {
        "seeds": seed_urls,
        **discovery_meta,
        "final_urls": [j["url"] for j in jobs],
        "crawl_depth": crawl_depth,
        "follow_links": follow_links,
        "list_expand": list_expand_meta,
        "jobs": [
            {"url": j["url"], "depth": j.get("depth"), "address": (j.get("address") or "")[:120]}
            for j in jobs
        ],
    }

    builders = engine_builders(args)
    run_stamp = new_run_stamp()
    st.session_state["last_run_stamp"] = run_stamp
    custom_out = Path(args.output_dir) if args.output_dir else None
    discovery_payload = {
        **st.session_state["sitemap_discovery"],
        "run_stamp": run_stamp,
    }

    limiter = RateLimiter(
        requests_per_minute=args.rpm,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
    )

    results: list[dict[str, Any]] = []
    by_site: dict[str, dict[str, Any]] = {}
    stopped_early = False
    i = 0

    # harvest_via_cdp() opens its own tab per call (see shared/chrome_cdp.py),
    # so concurrent workers each drive their own tab in the shared verified
    # browser instead of racing each other on one page — safe to run in
    # parallel even when a CDP session is active.
    max_workers = max(1, min(5, int(cfg.get("parallel_workers") or 1)))

    def _run_job(job: dict[str, Any]):
        job_args = copy.copy(args)
        job_args.iteration_choice = job.get("choice")
        job_args.autofill_address = job.get("address") or ""
        try:
            limiter.wait()
            result, attempts, dentist_meta = scrape_one(job_args, job["url"], builders)
            return result, attempts, dentist_meta, None
        except Exception as exc:  # noqa: BLE001
            return None, None, None, exc

    with st.status("Harvesting pages…", expanded=True) as run_status:
        progress = st.progress(0.0, text="Starting…")
        if max_workers > 1:
            run_status.write(f"Parallel workers: {max_workers}")
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            pending: dict[Future, dict[str, Any]] = {}

            while (jobs or pending) and len(results) < max_urls:
                while (
                    not stopped_early
                    and jobs
                    and len(pending) < max_workers
                    and len(results) + len(pending) < max_urls
                ):
                    job = jobs.popleft()
                    i += 1
                    job["_seq"] = i
                    url = job["url"]
                    depth = int(job.get("depth") or 0)
                    choice = job.get("choice")
                    if choice and choice.get("label"):
                        run_status.write(
                            f"[{i}] d{depth} {url} · {choice.get('kind')}={choice.get('label')[:80]}"
                        )
                    elif job.get("address"):
                        run_status.write(f"[{i}] d{depth} {url} · {job['address'][:80]}")
                    else:
                        run_status.write(f"[{i}] d{depth} {url}")
                    pending[executor.submit(_run_job, job)] = job

                if not pending:
                    break

                done, _ = futures_wait(pending.keys(), return_when=FIRST_COMPLETED)
                for future in done:
                    job = pending.pop(future)
                    i_job = job["_seq"]
                    url = job["url"]
                    depth = int(job.get("depth") or 0)
                    result, attempts, dentist_meta, exc = future.result()

                    if exc is not None:
                        run_status.write(f"[{i_job}] d{depth} {url} · error: {exc}")
                        error_payload = {
                            "url": url,
                            "engine": args.engine,
                            "status_code": 0,
                            "blocked": True,
                            "error": str(exc),
                            "_saved_stem": None,
                            "_output_dir": None,
                            "_site": site_slug(url),
                            "_depth": depth,
                        }
                        results.append(error_payload)
                        if args.stop_on_block:
                            stopped_early = True
                            run_status.write("Stopped early due to a block.")
                        progress.progress(
                            min(len(results) / max(max_urls, 1), 1.0),
                            text=f"Done {len(results)}/{max_urls} · queued {len(jobs) + len(pending)}",
                        )
                        continue

                    payload = build_payload(args, result, attempts)
                    if dentist_meta:
                        from main import merge_adapter_meta

                        payload = merge_adapter_meta(payload, dentist_meta)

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
                    bucket = by_site.setdefault(slug, {"dir": out_dir, "rows": []})
                    bucket["dir"] = out_dir

                    page = safe_page_stem(result.url or url)
                    extra = ""
                    if job.get("address"):
                        extra = "_" + "".join(
                            c if c.isalnum() else "_" for c in job["address"]
                        )[:40].strip("_")
                    stem = f"{i_job:03d}_{page}{extra}" if max_urls > 1 else f"{page}{extra}"
                    save_result(
                        out_dir,
                        stem,
                        payload,
                        result,
                        extra_html=None,
                        extra_json=None,
                        write_csv=args.csv,
                    )
                    if dentist_meta and dentist_meta.get("providers") is not None:
                        from engines.playwright_engine.dentist_search import (
                            save_providers_csv,
                            save_providers_json,
                        )

                        providers = dentist_meta.get("providers") or []
                        save_providers_json(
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
                        save_providers_csv(out_dir / f"{stem}.providers.csv", providers)
                    payload["_saved_stem"] = stem
                    payload["_output_dir"] = str(out_dir)
                    payload["_site"] = slug
                    payload["_depth"] = depth
                    results.append(payload)
                    bucket["rows"].append(payload)

                    if (
                        paginate
                        and pages_paginated < max_pages
                        and not payload.get("blocked")
                    ):
                        from shared.pagination import find_next_page_url

                        next_url = find_next_page_url(
                            getattr(result, "html", "") or "",
                            result.url or url,
                            selector=pagination_selector,
                        )
                        if next_url:
                            before = len(seen_jobs)
                            # Same depth: continuing a listing isn't a new link hop.
                            _enqueue(next_url, depth, front=True)
                            if len(seen_jobs) > before:
                                pages_paginated += 1
                                run_status.write(f"  Pagination: next page -> {next_url}")

                    if follow_links and depth + 1 < crawl_depth and not payload.get("blocked"):
                        html = getattr(result, "html", "") or ""
                        for link in same_site_page_urls(html, result.url or url, limit=max_urls):
                            _enqueue(link, depth + 1)

                    queued = len(results) + len(jobs) + len(pending)
                    progress.progress(
                        min(len(results) / max(max_urls, 1), 1.0),
                        text=f"Done {len(results)}/{max_urls} · queued {queued}",
                    )
                    run_status.update(
                        label=(
                            f"Harvesting… {len(results)} page(s), {len(jobs)} queued, "
                            f"{len(pending)} in flight"
                        ),
                        state="running",
                    )

                    if args.stop_on_block and payload.get("blocked"):
                        stopped_early = True
                        run_status.write("Stopped early due to a block.")

        for slug, bucket in by_site.items():
            out_dir = Path(bucket["dir"])
            rows = bucket["rows"]
            if len(rows) > 1:
                summary = out_dir / "batch_summary.json"
                summary.write_text(json.dumps(rows, indent=2), encoding="utf-8")
                if args.structured:
                    from shared.extract import save_structured_csv, save_structured_json

                    save_structured_json(out_dir / "structured.json", rows)
                    if args.csv:
                        save_structured_csv(out_dir / "structured.csv", rows)

        progress.progress(1.0, text="Complete")
        sites = ", ".join(sorted(by_site)) or "—"
        label = (
            f"Stopped early · {len(results)} page(s) → {sites}"
            if stopped_early
            else f"Scraped {len(results)} page(s) → {sites}"
        )
        run_status.update(label=label, state="complete")

    celebrate_run(results)
    return results


def celebrate_run(results: list[dict[str, Any]]) -> None:
    """Toast + balloons celebration after a scrape finishes."""
    if not results:
        st.toast("No pages scraped.", icon="⚠️")
        return
    failed = sum(1 for r in results if r.get("blocked") or r.get("status_code") in (0, 403))
    ok = len(results) - failed
    if failed:
        st.toast(f"Finished with {ok} ok · {failed} failed", icon="⚠️")
        return
    st.toast(f"Harvest complete — {ok} page(s)", icon="🌾")
    st.balloons()


def render_payload(payload: dict[str, Any], *, download_key: str = "payload") -> None:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Status", payload.get("status_code", "—"))
    c2.metric("Blocked", str(payload.get("blocked")))
    cf = payload.get("cloudflare")
    c3.metric("Cloudflare", "Yes" if cf else "No" if cf is False else "—")
    c4.metric("Elapsed (s)", payload.get("elapsed_seconds", "—"))
    c5.metric("Engine", str(payload.get("engine", "—"))[:24])

    if payload.get("cloudflare"):
        if payload.get("cloudflare_challenge"):
            st.warning("Cloudflare protected — bot challenge page detected.")
        else:
            st.info("Cloudflare protected — site is served through Cloudflare.")
        evidence = payload.get("cloudflare_evidence") or []
        if evidence:
            st.caption("Signals: " + ", ".join(str(e) for e in evidence[:8]))
    elif payload.get("blocked"):
        st.caption(
            "Blocked, but no Cloudflare fingerprints — likely another WAF (e.g. Akamai) or access rule."
        )

    st.markdown(f"**URL:** {payload.get('url', '—')}")
    if payload.get("title"):
        st.markdown(f"**Title:** {payload['title']}")
    elif payload.get("page_title"):
        st.markdown(f"**Title:** {payload['page_title']}")
    if payload.get("h1") or payload.get("headline"):
        st.markdown(f"**H1:** {payload.get('h1') or payload.get('headline')}")
    if payload.get("page_text"):
        with st.expander(
            f"Page text ({payload.get('page_text_length') or len(payload['page_text'])} chars)",
            expanded=True,
        ):
            st.text(payload["page_text"][:8_000])
            if len(payload["page_text"]) > 8_000:
                st.caption("Truncated in UI — full text is in the saved HTML under “Harvested page text”.")
    if payload.get("error"):
        st.error(payload["error"])

    stem = safe_page_stem(str(payload.get("url") or "result"))
    json_bytes = json.dumps(payload, indent=2, default=str).encode("utf-8")
    dl1, dl2, dl3 = st.columns(3, gap="medium")
    with dl1:
        st.download_button(
            "⬇ Download JSON",
            data=json_bytes,
            file_name=f"{stem}.json",
            mime="application/json",
            width="stretch",
            key=f"dl_json_{download_key}",
        )
    providers = payload.get("providers") or []
    if providers:
        with dl2:
            st.download_button(
                "⬇ Providers JSON",
                data=json.dumps(providers, indent=2, default=str).encode("utf-8"),
                file_name=f"{stem}.providers.json",
                mime="application/json",
                width="stretch",
                key=f"dl_providers_json_{download_key}",
            )
        with dl3:
            st.download_button(
                "⬇ Providers CSV",
                data=pd.DataFrame(providers).to_csv(index=False).encode("utf-8"),
                file_name=f"{stem}.providers.csv",
                mime="text/csv",
                width="stretch",
                key=f"dl_providers_csv_{download_key}",
            )

    if payload.get("dentist_search") or payload.get("site_adapter"):
        label = payload.get("adapter_label") or payload.get("site_adapter") or "Site adapter"
        harvest = payload.get("page_harvest")
        harvest_note = ""
        if harvest == "from_adapter":
            harvest_note = " · page HTML from adapter session"
        elif harvest is True:
            harvest_note = (
                f" · full page harvest via `{payload.get('page_engine')}` "
                f"({payload.get('html_length') or 0} bytes)"
            )
        elif harvest is False:
            harvest_note = " · page harvest off"
        elif payload.get("page_harvest_error"):
            harvest_note = f" · page harvest failed: {payload.get('page_harvest_error')}"
        st.info(
            f"{label} · "
            f"{payload.get('adapter_message') or payload.get('dentist_message') or ''} · "
            f"{payload.get('provider_count') or payload.get('dentist_returned') or 0} providers"
            + (
                f" / {payload.get('adapter_total') or payload.get('dentist_total') or '?'}"
                if payload.get("adapter_total") or payload.get("dentist_total")
                else ""
            )
            + harvest_note
        )
        if providers:
            st.subheader(f"Providers ({len(providers)})")
            st.dataframe(pd.DataFrame(providers), width="stretch")

    if payload.get("attempts"):
        st.subheader("Fallback attempts")
        st.dataframe(pd.DataFrame(payload["attempts"]), width="stretch")

    tabs = st.tabs(["Structured", "CTAs / FAQs", "Links", "Raw JSON", "CSV row"])

    with tabs[0]:
        cols = {
            "profile": payload.get("profile"),
            "domain": payload.get("domain"),
            "meta_description": payload.get("meta_description"),
            "link_count": payload.get("link_count"),
            "faq_count": len(payload.get("faqs") or []),
        }
        st.json(cols)
        if payload.get("business_types"):
            st.write("Business types:", payload["business_types"])
        if payload.get("stats"):
            st.write("Stats:", payload["stats"])
        if payload.get("headings_h2"):
            st.write("H2 headings:", payload["headings_h2"][:15])
        if payload.get("matches"):
            st.write("Selector matches:", payload["matches"][:20])
        if payload.get("preview"):
            st.text_area("Preview", payload["preview"], height=120)

    with tabs[1]:
        if payload.get("ctas"):
            st.write("CTAs")
            st.write(payload["ctas"])
        else:
            st.caption("No CTAs extracted")
        faqs = payload.get("faqs") or []
        if faqs:
            st.write("FAQs")
            st.dataframe(pd.DataFrame(faqs), width="stretch")
        else:
            st.caption("No FAQs extracted")

    with tabs[2]:
        links = payload.get("links") or []
        if links and isinstance(links[0], dict):
            st.dataframe(pd.DataFrame(links), width="stretch")
        elif links:
            st.write(links[:50])
        else:
            st.caption("No links")

    with tabs[3]:
        view = {k: v for k, v in payload.items() if k != "providers"}
        st.download_button(
            "⬇ Download this JSON view",
            data=json.dumps(view, indent=2, default=str).encode("utf-8"),
            file_name=f"{stem}.json",
            mime="application/json",
            key=f"dl_json_tab_{download_key}",
        )
        st.json(view)
        if payload.get("providers"):
            st.caption(f"{len(payload['providers'])} providers omitted from JSON view — use Providers download above.")

    with tabs[4]:
        flat = flatten_for_csv(payload)
        st.download_button(
            "⬇ Download CSV row",
            data=pd.DataFrame([flat]).to_csv(index=False).encode("utf-8"),
            file_name=f"{stem}.csv",
            mime="text/csv",
            key=f"dl_csv_row_{download_key}",
        )
        st.dataframe(pd.DataFrame([flat]), width="stretch")


def sidebar_config() -> dict[str, Any]:
    st.sidebar.title("Config")
    st.sidebar.caption("Hover ? on each control for help.")

    engine = st.sidebar.selectbox(
        "Engine",
        list(ENGINES),
        index=list(ENGINES).index("auto"),
        help=short("engine"),
    )
    profile_names = available_profiles() or list(PROFILES.keys())
    if not profile_names:
        profile_names = ["generic"]

    # One-shot switch from Profiles tab Save / "Use this profile" — do NOT
    # overwrite the sidebar on every run (that blocks manual switching).
    force = st.session_state.pop("profile_force_select", None)
    if force and force in profile_names:
        st.session_state["sidebar_profile_select"] = force

    current = st.session_state.get("sidebar_profile_select")
    if current not in profile_names:
        st.session_state["sidebar_profile_select"] = (
            "generic" if "generic" in profile_names else profile_names[0]
        )

    profile = st.sidebar.selectbox(
        "Extract profile (metadata)",
        profile_names,
        help=short("profile"),
        key="sidebar_profile_select",
    )
    st.session_state["selected_profile"] = profile

    try:
        meta = load_profile(profile)
        st.sidebar.markdown(f"**Active:** `{profile}`")
        st.sidebar.caption(meta.get("description") or "No description")
        keys = [f.get("key") for f in (meta.get("fields") or []) if f.get("key")]
        st.sidebar.markdown("**Fields in this profile**")
        if keys:
            for k in keys:
                st.sidebar.markdown(f"- `{k}`")
        else:
            st.sidebar.caption("(no fields)")
        st.sidebar.caption("Edit fields in the **Profiles** tab, then save and pick the profile here.")
    except Exception as exc:  # noqa: BLE001
        st.sidebar.error(f"Could not load `{profile}`: {exc}")

    st.sidebar.markdown("### Site crawl")
    crawl_sitemap = st.sidebar.checkbox(
        "Use sitemap.xml when the site publishes one",
        value=True,
        help=short("crawl_sitemap"),
    )
    follow_links = st.sidebar.checkbox(
        "Follow in-site links (any website)",
        value=True,
        key="follow_site_links",
        help=short("follow_links"),
    )
    crawl_depth = st.sidebar.number_input(
        "Crawl depth (link hops from seed)",
        min_value=1,
        value=3,
        step=1,
        help=short("crawl_depth"),
    )
    force_sitemap = st.sidebar.checkbox(
        "Force sitemap even for deep URLs",
        value=False,
        help=short("force_sitemap"),
    )
    force_page_only = st.sidebar.checkbox(
        "Page only (disable crawl)",
        value=False,
        help=short("force_page_only"),
    )
    max_urls = st.sidebar.number_input(
        "Max pages to scrape",
        min_value=1,
        value=20,
        step=1,
        help=short("max_urls"),
    )
    max_sitemaps = st.sidebar.number_input(
        "Max leaf sitemaps",
        min_value=1,
        value=20,
        step=1,
        help=short("max_sitemaps"),
    )
    paginate = st.sidebar.checkbox(
        "Follow pagination (Next page links)",
        value=True,
        help=short("paginate"),
    )
    max_pages = st.sidebar.number_input(
        "Max pages per listing",
        min_value=1,
        value=20,
        step=1,
        help=short("max_pages"),
    )
    with st.sidebar.expander("Custom pagination selector (optional)", expanded=False):
        pagination_selector = st.text_input(
            "'Next page' CSS selector",
            value="",
            placeholder="a.pagination-next",
            help=short("pagination_selector"),
        )

    with st.sidebar.expander("Custom sitemaps (optional)", expanded=False):
        sitemap_urls_text = st.text_area(
            "Sitemap URLs (one per line)",
            value="",
            placeholder="https://example.com/sitemap.xml",
            help=short("sitemap_urls"),
        )
        uploaded = st.file_uploader(
            "Upload sitemap XML / .gz",
            type=["xml", "gz", "txt"],
            accept_multiple_files=True,
            help=short("sitemap_files"),
        )

    st.sidebar.markdown("### Output options")
    structured = st.sidebar.checkbox(
        "Structured extract", value=True, help=short("structured")
    )
    write_csv = st.sidebar.checkbox("Write CSV", value=True, help=short("write_csv"))
    adapter_page_harvest = st.sidebar.checkbox(
        "Full page harvest with adapters",
        value=True,
        help=(
            "When a site adapter runs (Medicare / NPPES / InsureKidsNow dentist), also render "
            "the landing page with Playwright. Every scrape (including sitemap pages) always "
            "saves visible page_text in JSON/CSV."
        ),
    )
    extract_links = st.sidebar.checkbox(
        "Extract links (non-structured)",
        value=False,
        help=short("extract_links"),
    )
    stop_on_block = st.sidebar.checkbox(
        "Stop batch on block", value=False, help=short("stop_on_block")
    )
    selector = st.sidebar.text_input(
        "CSS selector (optional)", value="", help=short("selector")
    )
    output_dir = st.sidebar.text_input(
        "Output dir override",
        value="",
        placeholder="output/auto/www.example.com",
        help=short("output_dir"),
    )

    st.sidebar.markdown("### Concurrency")
    parallel_workers = st.sidebar.selectbox(
        "Parallel workers",
        [1, 2, 3, 4, 5],
        index=0,
        help=(
            "How many URLs to scrape at the same time. 1 = sequential "
            "(current behavior). Workers pick up the next queued URL as "
            "soon as they finish one — up to 5 at a time."
        ),
    )

    st.sidebar.markdown("### Rate limiting")
    rpm = st.sidebar.number_input(
        "Requests / minute (0 = off)",
        min_value=0.0,
        value=0.0,
        step=1.0,
        help=short("rpm"),
    )
    min_delay = st.sidebar.number_input(
        "Min delay (s)", min_value=0.0, value=0.5, step=0.1, help=short("min_delay")
    )
    max_delay = st.sidebar.number_input(
        "Max delay (s)", min_value=0.0, value=1.5, step=0.1, help=short("max_delay")
    )

    with st.sidebar.expander("LLM (Agent crawler)", expanded=False):
        llm_provider = st.selectbox(
            "LLM provider",
            list(PROVIDERS),
            index=0,
            format_func=lambda p: {
                "anthropic": "Anthropic Claude",
                "openai": "OpenAI",
                "gemini": "Google Gemini",
            }.get(p, p),
            help=short("llm_provider"),
        )
        default_key = resolve_api_key(llm_provider, None)
        llm_api_key = st.text_input(
            "LLM API key",
            value=default_key,
            type="password",
            help=short("llm_api_key"),
        )
        choices = list(MODEL_CHOICES.get(llm_provider) or [DEFAULT_MODELS[llm_provider]])
        default_model = DEFAULT_MODELS.get(llm_provider, choices[0])
        pick = st.selectbox(
            "Model",
            choices + ["(custom)"],
            index=choices.index(default_model) if default_model in choices else 0,
            help=short("llm_model"),
            key=f"llm_model_pick_{llm_provider}",
        )
        if pick == "(custom)":
            llm_model = st.text_input(
                "Custom model id",
                value=default_model,
                help=short("llm_model"),
                key=f"llm_model_custom_{llm_provider}",
            )
        else:
            llm_model = pick
            st.caption(f"Using `{llm_model}`")

    with st.sidebar.expander("Proxy & CAPTCHA (optional — skip for most users)", expanded=False):
        st.caption(
            "Leave all blank unless you already have a proxy or a paid CAPTCHA account. "
            "InsureKidsNow / Playwright crawls do **not** need these."
        )
        proxy = st.text_input(
            "Proxy URL (optional)",
            value=os.getenv("PROXY_URL", ""),
            placeholder="leave empty, or http://user:pass@host:port",
            help=short("proxy"),
        )
        captcha_provider = st.selectbox(
            "CAPTCHA provider (optional)",
            ["", "2captcha", "anticaptcha", "capsolver", "capmonster", "deathbycaptcha", "9kw"],
            index=0,
            format_func=lambda x: "(none — recommended)" if x == "" else x,
            help=short("captcha_provider"),
        )
        captcha_api_key = st.text_input(
            "CAPTCHA API key (optional)",
            value=os.getenv("CAPTCHA_API_KEY", ""),
            type="password",
            help=short("captcha_api_key"),
        )

    with st.sidebar.expander("cloudscraper", expanded=False):
        browser = st.selectbox(
            "Browser fingerprint", ["chrome", "firefox"], help=short("browser")
        )
        platform = st.selectbox(
            "Platform",
            ["windows", "linux", "darwin", "android", "ios"],
            help=short("platform"),
        )
        delay = st.number_input(
            "JS challenge delay (s)",
            min_value=0.0,
            value=5.0,
            step=0.5,
            help=short("delay"),
        )
        retries = st.number_input(
            "Retries", min_value=0, value=2, step=1, help=short("retries")
        )
        timeout = st.number_input(
            "HTTP timeout (s)", min_value=5, value=30, step=5, help=short("timeout")
        )
        interpreter = st.selectbox(
            "Interpreter",
            ["", "native", "nodejs", "js2py"],
            help=short("interpreter"),
        )
        debug = st.checkbox("Debug logging", value=False, help=short("debug"))

    with st.sidebar.expander("Browser + optional form hints", expanded=False):
        st.caption(
            "Run scrape opens Edge/Chrome and crawls the site. Cities and other form "
            "values are taken from **that site** (sitemap paths, select options, "
            "autocomplete suggestions). Hints below are optional overrides only."
        )
        # Drop leftover AU demo values from older sessions / .autofill.json.
        _stale = {
            "sydney",
            "melbourne",
            "brisbane",
            "perth",
            "adelaide",
            "canberra",
            "newcastle",
            "wollongong",
            "gold coast",
            "parramatta",
            "bondi",
            "surry hills",
        }
        for _key in (
            "autofill_address",
            "autofill_city",
            "autofill_zip",
            "autofill_search",
            "expand_seeds",
            "adapter_dentist_location",
            "dentist_location",
        ):
            raw = str(st.session_state.get(_key) or "")
            low = raw.strip().lower()
            if low in _stale or any(city in low for city in _stale):
                st.session_state[_key] = ""
        verify_browser = st.selectbox(
            "Browser for scrape (Edge/Chrome)",
            ["edge", "chrome"],
            index=0,
            format_func=lambda x: "Microsoft Edge" if x == "edge" else "Google Chrome",
            key="scrape_verify_browser",
            help="Opened automatically when you click Run scrape.",
        )
        verify_wait_secs = st.number_input(
            "Max wait for Cloudflare (seconds)",
            min_value=30,
            value=180,
            step=30,
            key="scrape_verify_wait_secs",
        )
        expand_form_lists = st.checkbox(
            "Read live forms / selects / links before crawl",
            value=True,
            key="expand_form_lists",
        )
        expand_seeds = st.text_area(
            "Optional type-ahead seeds (only if the site has autocomplete)",
            value="",
            height=80,
            key="expand_seeds",
            help="Leave empty for a normal site crawl. Only needed for combobox suggestion lists.",
        )
        autofill_address = st.text_input(
            "Optional address hint",
            value="",
            key="autofill_address",
        )
        a1, a2 = st.columns(2)
        with a1:
            autofill_city = st.text_input("Optional city", value="", key="autofill_city")
        with a2:
            autofill_zip = st.text_input("Optional ZIP", value="", key="autofill_zip")
        autofill_email = st.text_input("Optional email", value="", key="autofill_email")
        autofill_search = st.text_input(
            "Optional search query",
            value="",
            key="autofill_search",
        )
        autofill_submit = st.checkbox(
            "Submit after filling optional hints",
            value=False,
            key="autofill_submit",
        )

    with st.sidebar.expander("Playwright / FlareSolverr", expanded=False):
        headed = st.checkbox("Show browser (headed)", value=False, help=short("headed"))
        wait_human = st.checkbox(
            "Wait for me to pass bot check",
            value=False,
            help=short("wait_human"),
            disabled=not headed,
        )
        wait_human_seconds = st.number_input(
            "Human-wait seconds",
            min_value=30,
            value=120,
            step=30,
            help=short("wait_human_seconds"),
            disabled=not (headed and wait_human),
        )
        reuse_profile = st.checkbox(
            "Reuse browser profile (cookies)",
            value=True,
            help=short("browser_profile"),
        )
        browser_profile = st.text_input(
            "Browser profile folder",
            value=str(Path("output") / ".browser_profiles" / "default"),
            help=short("browser_profile"),
            disabled=not reuse_profile,
        )
        if headed and wait_human:
            st.caption(
                "A Chrome window will open. Complete the DoorDash/Cloudflare check there. "
                "Cookies are saved to the profile for later URLs. Use engine **playwright** "
                "(not auto/flaresolverr) for this mode."
            )
        settle_ms = st.number_input(
            "Settle ms", min_value=0, value=5000, step=500, help=short("settle_ms")
        )
        timeout_ms = st.number_input(
            "Timeout ms",
            min_value=5000,
            value=60000,
            step=5000,
            help=short("timeout_ms"),
        )
        flaresolverr_url = st.text_input(
            "FlareSolverr API URL",
            value=os.getenv("FLARESOLVERR_URL", "http://localhost:8191/v1"),
            help=short("flaresolverr_url"),
        )
        auto_order = st.text_input(
            "Auto engine order",
            value="cloudscraper,playwright,flaresolverr",
            help=short("auto_order"),
        )

    with st.sidebar.expander("Extra headers", expanded=False):
        headers_text = st.text_area(
            "One per line: Key: Value",
            value="",
            placeholder="Accept-Language: en-US\nReferer: https://example.com",
            help=short("headers_text"),
        )

    # Site-adapter fields live on the Scrape tab (context-aware). Session keeps Agent fills.
    from shared.site_adapters import collect_adapter_param_keys

    adapter_cfg = {
        key: ((st.session_state.get(f"adapter_{key}") or "").strip() or None)
        for key in collect_adapter_param_keys()
    }

    return {
        "engine": engine,
        "profile": profile,
        "structured": structured,
        "write_csv": write_csv,
        "adapter_page_harvest": adapter_page_harvest,
        "parallel_workers": int(parallel_workers),
        "extract_links": extract_links,
        "stop_on_block": stop_on_block,
        "selector": selector.strip(),
        "output_dir": output_dir.strip(),
        "rpm": float(rpm),
        "min_delay": float(min_delay),
        "max_delay": float(max_delay),
        "proxy": proxy.strip(),
        "captcha_provider": captcha_provider or None,
        "captcha_api_key": captcha_api_key.strip(),
        "browser": browser,
        "platform": platform,
        "delay": float(delay),
        "retries": int(retries),
        "timeout": int(timeout),
        "interpreter": interpreter or None,
        "debug": debug,
        "headed": headed,
        "wait_human_seconds": int(wait_human_seconds) if (headed and wait_human) else 0,
        "browser_profile": (browser_profile.strip() if reuse_profile else None),
        "settle_ms": int(settle_ms),
        "timeout_ms": int(timeout_ms),
        "flaresolverr_url": flaresolverr_url.strip(),
        "auto_order": auto_order.strip(),
        **adapter_cfg,
        "headers_text": headers_text,
        "crawl_sitemap": crawl_sitemap,
        "follow_links": bool(follow_links),
        "crawl_depth": int(crawl_depth),
        "force_sitemap": force_sitemap,
        "force_page_only": force_page_only,
        "max_urls": int(max_urls),
        "max_sitemaps": int(max_sitemaps),
        "paginate": bool(paginate),
        "max_pages": int(max_pages),
        "pagination_selector": pagination_selector.strip() or None,
        "sitemap_urls": [
            u.strip()
            for u in sitemap_urls_text.splitlines()
            if u.strip() and not u.strip().startswith("#")
        ],
        "sitemap_files": _save_uploaded_sitemaps(uploaded),
        "llm_provider": llm_provider,
        "llm_api_key": llm_api_key.strip(),
        "llm_model": llm_model.strip(),
        "autofill_address": (autofill_address or "").strip(),
        "autofill_city": (autofill_city or "").strip(),
        "autofill_zip": (autofill_zip or "").strip(),
        "autofill_email": (autofill_email or "").strip(),
        "autofill_search": (autofill_search or "").strip(),
        "autofill_submit": bool(autofill_submit),
        "expand_form_lists": bool(expand_form_lists),
        "expand_seeds": expand_seeds,
        "verify_browser": verify_browser,
        "verify_wait_secs": int(verify_wait_secs),
    }


def _save_uploaded_sitemaps(uploaded) -> list[Path]:
    if not uploaded:
        return []
    dest = ROOT / "output" / "_uploads"
    dest.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for f in uploaded:
        path = dest / f.name
        path.write_bytes(f.getvalue())
        paths.append(path)
    return paths


def sync_adapter_defaults_from_overrides() -> None:
    """Copy Agent plan overrides into adapter widget session keys once."""
    from shared.site_adapters import collect_adapter_param_keys

    overrides = st.session_state.get("agent_cfg_overrides") or {}
    force = bool(st.session_state.pop("_adapter_from_agent", None))
    for key in collect_adapter_param_keys():
        val = overrides.get(key)
        if val is None:
            continue
        session_key = f"adapter_{key}"
        if force or session_key not in st.session_state:
            st.session_state[session_key] = str(val)


def render_site_adapters(urls: list[str], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Site adapters = form fields needed to crawl.

    1) Specialized known adapters (IKN / Medicare / NPPES) when URL matches.
    2) Otherwise scrape auto-fills from sidebar seeds — no Discover step.
    """
    from shared.site_adapters import collect_adapter_param_keys, match_adapters_for_urls

    cfg = cfg or {}
    sync_adapter_defaults_from_overrides()
    out: dict[str, Any] = {k: None for k in collect_adapter_param_keys()}
    # dynamic discovery values
    out["discovered_form_values"] = {}
    out["discovered_form"] = None
    out["use_discovered_form"] = False

    matched = [
        a
        for a in match_adapters_for_urls(urls)
        if getattr(a, "id", "") != "generic_page"
    ]

    if not urls:
        st.info("Paste a seed URL above, then click **Run scrape**.")
        return out

    # --- Specialized adapters (hardcoded form/API sites) ---
    for adapter in matched:
        with st.expander(f"Known adapter · {adapter.name}", expanded=True):
            st.caption(adapter.description)
            fields = adapter.fields()
            for field in fields:
                st.session_state.setdefault(field.session_key, "")
            cols = st.columns(2, gap="medium")
            values: dict[str, str] = {}
            for i, field in enumerate(fields):
                with cols[i % 2]:
                    raw = st.text_input(
                        field.label + (" *" if field.required else ""),
                        placeholder=field.placeholder,
                        help=field.help_text or None,
                        key=field.session_key,
                    )
                    values[field.key] = (raw or "").strip()
            missing = [f.label for f in fields if f.required and not values.get(f.key)]
            if missing:
                st.warning("Required for listing search: " + ", ".join(missing))
            for key, val in values.items():
                if key.endswith("_state") and val:
                    out[key] = val.upper()
                else:
                    out[key] = val or None

    # Optional inspect-only UI. Run scrape does not require this.
    seed = urls[0]
    with st.expander("Optional: inspect form fields", expanded=False):
        st.caption(
            "Not required. **Run scrape** already opens the browser, fills forms, "
            "and expands address lists. Use this only if you want to preview fields."
        )

        profile = cfg.get("browser_profile") or str(
            Path("output") / ".browser_profiles" / "doordash"
        )
        cdp_port = int(
            (st.session_state.get("cdp_launch") or {}).get("port") or 9222
        )

        st.markdown("##### DoorDash / Cloudflare")
        verify_browser = st.selectbox(
            "Verification browser",
            ["edge", "chrome"],
            index=0,
            format_func=lambda x: "Microsoft Edge" if x == "edge" else "Google Chrome",
            key="discover_verify_browser",
            help="Separate from the Edge tab where Streamlit is open.",
        )
        wait_secs = st.number_input(
            "Max wait for Cloudflare (seconds)",
            min_value=30,
            value=180,
            step=30,
            key="discover_auto_wait_secs",
        )
        st.info(
            "One click: open Edge/Chrome → wait until the site loads (cookies reuse if you "
            "already verified) → scan forms. If a **Verify you are human** box appears, "
            "click it in that window; discovery continues automatically."
        )
        discover_auto = st.button(
            "🔍 Preview form fields",
            width="stretch",
            key="discover_auto_btn",
        )

        if discover_auto:
            from shared.form_discover import discover_forms_auto

            with st.spinner(
                "Opening browser and waiting until DoorDash is ready "
                f"(up to {int(wait_secs)}s)…"
            ):
                try:
                    launched, payload = discover_forms_auto(
                        seed,
                        user_data_dir=profile,
                        prefer=verify_browser,
                        timeout_seconds=int(wait_secs),
                        settle_ms=int(cfg.get("settle_ms") or 3_000),
                    )
                    st.session_state["cdp_launch"] = launched
                    st.session_state["form_discovery"] = payload
                    st.session_state["form_discovery_seed"] = seed
                    if payload.get("error") and not payload.get("forms"):
                        st.error(payload["error"])
                    else:
                        st.toast(
                            f"Found {payload.get('form_count', 0)} form(s)",
                            icon="🔎",
                        )
                except Exception as exc:  # noqa: BLE001
                    st.exception(exc)

        if st.session_state.get("cdp_launch"):
            launched = st.session_state["cdp_launch"]
            if launched.get("port"):
                st.caption(
                    f"Debug port `{launched.get('port')}` · "
                    f"{launched.get('browser') or 'browser'} · "
                    f"`{launched.get('user_data_dir')}`"
                )

        with st.expander("Manual steps (only if auto-discover fails)", expanded=False):
            st.caption("Same as before: open browser, verify yourself, then continue.")
            m1, m2 = st.columns(2, gap="medium")
            with m1:
                open_chrome = st.button(
                    "1 · Open browser",
                    width="stretch",
                    key="discover_open_chrome",
                )
            with m2:
                continue_cdp = st.button(
                    "2 · Continue after verification",
                    width="stretch",
                    key="discover_continue_cdp",
                )
            if open_chrome:
                from shared.chrome_cdp import launch_chrome_for_verification

                try:
                    launched = launch_chrome_for_verification(
                        seed,
                        user_data_dir=profile,
                        port=None,
                        prefer=verify_browser,
                    )
                    st.session_state["cdp_launch"] = launched
                    if launched.get("ok"):
                        st.success(launched.get("message") or "Browser opened.")
                    else:
                        st.error(launched.get("message") or "Failed to open browser.")
                except Exception as exc:  # noqa: BLE001
                    st.exception(exc)
            if continue_cdp:
                launched = st.session_state.get("cdp_launch") or {}
                port = int(launched.get("port") or cdp_port)
                with st.spinner(f"Connecting on port {port}…"):
                    from shared.form_discover import discover_forms_via_cdp

                    try:
                        payload = discover_forms_via_cdp(
                            seed,
                            port=port,
                            settle_ms=int(cfg.get("settle_ms") or 3_000),
                            navigate=False,
                        )
                        st.session_state["form_discovery"] = payload
                        st.session_state["form_discovery_seed"] = seed
                        if payload.get("error") and not payload.get("forms"):
                            st.error(payload["error"])
                        else:
                            st.toast(
                                f"Found {payload.get('form_count', 0)} form(s)",
                                icon="🔎",
                            )
                    except Exception as exc:  # noqa: BLE001
                        st.exception(exc)

        with st.expander("Advanced: Playwright-only discovery", expanded=False):
            use_pw = st.checkbox(
                "Use Playwright for discovery (JS forms)",
                value=False,
                key="discover_use_playwright",
            )
            discover_human = st.checkbox(
                "Show browser & wait for bot check",
                value=True,
                key="discover_wait_human",
                disabled=not use_pw,
            )
            discover_wait_secs = st.number_input(
                "Seconds to wait for you to pass the check",
                min_value=30,
                value=max(120, int(cfg.get("wait_human_seconds") or 120)),
                step=30,
                key="discover_wait_secs",
                disabled=not (use_pw and discover_human),
            )
            discover = st.button(
                "🔍 Discover via Playwright",
                width="stretch",
                key="discover_playwright_btn",
            )
            if discover:
                headed = bool(discover_human) if use_pw else False
                wait_human = int(discover_wait_secs) if headed else 0
                msg = (
                    f"Playwright Chrome for {wait_human}s…"
                    if wait_human
                    else f"GET {seed}…"
                )
                with st.spinner(msg):
                    from shared.form_discover import discover_forms_via_fetch

                    try:
                        payload = discover_forms_via_fetch(
                            seed,
                            use_playwright=use_pw,
                            headed=headed,
                            settle_ms=int(cfg.get("settle_ms") or 5_000),
                            timeout_ms=int(cfg.get("timeout_ms") or 60_000),
                            wait_human_seconds=wait_human,
                            browser_profile=profile if use_pw else None,
                        )
                        st.session_state["form_discovery"] = payload
                        st.session_state["form_discovery_seed"] = seed
                        st.toast(
                            f"Found {payload.get('form_count', 0)} form(s)",
                            icon="🔎",
                        )
                    except Exception as exc:  # noqa: BLE001
                        st.exception(exc)

        discovery = st.session_state.get("form_discovery")
        if st.session_state.get("form_discovery_seed") != seed:
            discovery = None

        if not discovery:
            return out

        if discovery.get("error") and not discovery.get("forms"):
            st.error(f"Discovery failed: {discovery['error']}")
            return out

        st.success(
            f"Scanned `{discovery.get('url')}` via **{discovery.get('engine')}** · "
            f"{discovery.get('form_count', 0)} form(s) · "
            f"{discovery.get('html_length', 0)} HTML bytes"
        )

        forms = discovery.get("forms") or []
        if not forms:
            st.warning(
                "No forms/inputs found on this page (static HTML may be a JS shell, "
                "or the page has no crawl form). You can still Run scrape for page text."
            )
            return out

        labels = [
            f"{f.get('index')}. {f.get('name')} · {len(f.get('fields') or [])} fields · "
            f"{(f.get('method') or 'get').upper()} {(f.get('action') or '')[:60]}"
            for f in forms
        ]
        pick = st.selectbox("Form to use as site adapter", labels, key="discovered_form_pick")
        form = forms[labels.index(pick)]
        st.session_state["discovered_form_selected"] = form

        st.markdown("#### Fill discovered fields")
        filled: dict[str, str] = {}
        cols = st.columns(2, gap="medium")
        for i, field in enumerate(form.get("fields") or []):
            key = field.get("key") or field.get("name")
            label = field.get("label") or key
            req = bool(field.get("required"))
            ftype = field.get("field_type") or "text"
            session_key = f"disc_field_{seed}_{form.get('index')}_{key}"
            with cols[i % 2]:
                if ftype == "select" and field.get("options"):
                    opts = field["options"]
                    opt_labels = [
                        f"{o.get('label')} ({o.get('value')})" if o.get("value") != o.get("label") else str(o.get("label"))
                        for o in opts
                    ]
                    choice = st.selectbox(
                        label + (" *" if req else ""),
                        options=[""] + opt_labels,
                        key=session_key,
                        help=f"name=`{field.get('name')}`",
                    )
                    if choice and choice in opt_labels:
                        filled[key] = opts[opt_labels.index(choice)].get("value") or ""
                    else:
                        filled[key] = ""
                else:
                    filled[key] = st.text_input(
                        label + (" *" if req else ""),
                        value="",
                        placeholder=field.get("placeholder") or "",
                        key=session_key,
                        help=f"name=`{field.get('name')}` · type={ftype}",
                    )
        missing = [
            f.get("label") or f.get("name")
            for f in (form.get("fields") or [])
            if f.get("required") and not (filled.get(f.get("key") or f.get("name")) or "").strip()
        ]
        if missing:
            st.warning("Required: " + ", ".join(str(m) for m in missing))

        submit_form = st.checkbox(
            "Submit form during scrape (Playwright fill + click submit)",
            value=True,
            key="discovered_form_submit",
        )
        out["discovered_form"] = form
        out["discovered_form_values"] = filled
        out["use_discovered_form"] = True
        out["discovered_form_submit"] = submit_form
        out["discovered_form_url"] = discovery.get("url") or seed

    return out


def page_scrape(cfg: dict[str, Any]) -> None:
    st.markdown("## Scrape")
    st.caption(
        "Paste any site URL and click **Run scrape**. The app opens Edge/Chrome if needed, "
        "reads whatever that site exposes (sitemap, nav links, forms, selects), and crawls "
        "to the **depth** and **max pages** in the sidebar. No address fields required. "
        "Results: `output/<engine>/<website>/<timestamp>/`."
    )

    applied = st.session_state.get("agent_applied_urls")
    default_urls = "\n".join(applied) if applied else "https://example.com"
    urls_text = st.text_area("Seed URL(s) (one per line)", value=default_urls, height=100)
    urls = [u.strip() for u in urls_text.splitlines() if u.strip() and not u.strip().startswith("#")]

    adapters = render_site_adapters(urls, cfg)
    cfg = {**cfg, **adapters}

    # Reuse the Chrome window that passed Cloudflare verification.
    launched = st.session_state.get("cdp_launch") or {}
    if launched.get("ok") and launched.get("port"):
        cfg["cdp_port"] = int(launched["port"])
        if not cfg.get("browser_profile"):
            cfg["browser_profile"] = launched.get("user_data_dir")

    mode = "page-only"
    if cfg.get("force_page_only"):
        mode = "page-only"
    elif cfg.get("sitemap_urls") or cfg.get("sitemap_files"):
        mode = "custom-sitemaps + in-site links"
    elif cfg.get("follow_links", True) and cfg.get("crawl_sitemap"):
        mode = f"sitemap + links (depth {cfg.get('crawl_depth', 3)})"
    elif cfg.get("follow_links", True):
        mode = f"in-site links (depth {cfg.get('crawl_depth', 3)})"
    elif cfg.get("crawl_sitemap"):
        mode = "sitemap only"

    dentist_note = ""
    from shared.site_adapters import match_adapters_for_urls

    matched = [
        a
        for a in match_adapters_for_urls(urls)
        if getattr(a, "id", "") != "generic_page"
    ]
    if matched:
        names = ", ".join(a.name for a in matched)
        dentist_note = f" · known adapter **{names}**"
    elif cfg.get("use_discovered_form") and cfg.get("discovered_form"):
        dentist_note = (
            f" · discovered form **{(cfg.get('discovered_form') or {}).get('name') or 'form'}**"
        )

    st.info(
        f"Engine **{cfg['engine']}** · profile **{cfg['profile']}** · "
        f"crawl **{mode}** · max pages **{cfg.get('max_urls', 50)}** · "
        f"CSV={'on' if cfg['write_csv'] else 'off'}{dentist_note}"
        f" · page harvest={'on' if cfg.get('adapter_page_harvest', True) else 'off'}"
    )
    if cfg.get("cdp_port"):
        st.success(
            f"Verified browser already open on CDP port **{cfg['cdp_port']}** — "
            "Run scrape will reuse it."
        )
    else:
        st.info(
            "Run scrape will open Edge/Chrome automatically. "
            "If **Verify you are human** appears, click it in that window once."
        )

    col_a, col_b, col_c = st.columns([1, 1, 2], gap="medium")
    with col_a:
        run = st.button("🚀 Run scrape", type="primary", width="stretch")
    with col_b:
        if st.button("Clear last run", width="stretch"):
            st.session_state.pop("last_results", None)
            st.session_state.pop("sitemap_discovery", None)
            st.toast("Cleared last run", icon="🧹")
            st.rerun()

    if run:
        if not urls:
            st.error("Enter at least one URL")
            return
        for adapter in matched:
            if not adapter.is_ready(adapters):
                required = [f.label for f in adapter.fields() if f.required]
                st.warning(
                    f"**{adapter.name}** listings need: {', '.join(required)}. "
                    "Running without that listing search (page harvest / discovered form still work)."
                )
        if adapters.get("use_discovered_form") and adapters.get("discovered_form"):
            form = adapters["discovered_form"]
            values = adapters.get("discovered_form_values") or {}
            missing = [
                f.get("label") or f.get("name")
                for f in (form.get("fields") or [])
                if f.get("required")
                and not str(values.get(f.get("key") or f.get("name") or "") or "").strip()
            ]
            if missing:
                st.warning(
                    "Discovered form still missing: "
                    + ", ".join(str(m) for m in missing)
                    + " — fill them for a better crawl, or continue for page-only."
                )
        cfg = {**cfg, "urls": urls}
        with st.spinner("Opening browser if needed, expanding lists, then scraping…"):
            try:
                results = run_scrape(cfg)
                st.session_state["last_results"] = results
            except Exception as exc:  # noqa: BLE001
                st.exception(exc)
                return

    discovery = st.session_state.get("sitemap_discovery")
    if discovery:
        with st.expander("Sitemap discovery details", expanded=True):
            st.write(f"Final page URLs: **{len(discovery.get('final_urls') or [])}**")
            for exp in discovery.get("expansions") or []:
                st.markdown(
                    f"- Seed `{exp.get('seed')}` · mode **{exp.get('mode')}** · "
                    f"pages={exp.get('page_count')} · sitemaps={len(exp.get('sitemaps') or [])}"
                )
                if exp.get("errors"):
                    st.caption("Notes: " + " | ".join(exp["errors"][:5]))
            if discovery.get("final_urls"):
                st.dataframe(
                    pd.DataFrame({"url": discovery["final_urls"]}),
                    width="stretch",
                    height=220,
                )

    results = st.session_state.get("last_results") or []
    if not results:
        st.markdown("### Tip")
        st.info(
            "Homepage URLs auto-crawl the sitemap (up to max URLs). "
            "Use **Page only** in the sidebar to scrape just that page."
        )
        st.code(
            "python main.py playwright https://www.zomato.com/ --sitemap --max-urls 20 --csv\n"
            "python main.py playwright https://www.zomato.com/ --no-sitemap",
            language="bash",
        )
        return

    st.markdown("### Last run results")
    failed = [r for r in results if r.get("blocked") or r.get("status_code") in (0, 403)]
    if failed:
        st.error(
            f"{len(failed)}/{len(results)} scrape(s) failed — fields look empty because "
            "no page HTML was returned. Check the Error / Attempts below."
        )
    overview = pd.DataFrame(
        [
            {
                "engine": r.get("engine"),
                "url": r.get("url"),
                "status": r.get("status_code"),
                "blocked": r.get("blocked"),
                "cloudflare": r.get("cloudflare"),
                "title": r.get("title"),
                "elapsed": r.get("elapsed_seconds"),
                "output": r.get("_output_dir"),
            }
            for r in results
        ]
    )
    st.dataframe(overview, width="stretch")

    labels = [f"{i+1}. {r.get('url', 'result')}" for i, r in enumerate(results)]
    pick = st.selectbox("Inspect result", labels)
    idx = labels.index(pick)
    render_payload(results[idx], download_key=f"scrape_{idx}")


def page_agent(cfg: dict[str, Any]) -> None:
    st.header("LLM Agent crawler")
    st.caption(
        "Describe how you want to crawl. The selected prompt version (system template) "
        "plus your instructions are sent to the LLM, which returns a JSON crawl plan."
    )

    versions = list_versions()
    version_ids = [v["id"] for v in versions]
    active = get_active_id()
    labels = {
        v["id"]: f"{v['id']} — {v.get('name') or v['id']}"
        + (" ★" if v["id"] == active else "")
        for v in versions
    }

    c1, c2 = st.columns([3, 1], vertical_alignment="bottom", gap="medium")
    with c1:
        selected = st.selectbox(
            "Prompt version",
            version_ids,
            index=version_ids.index(active) if active in version_ids else 0,
            format_func=lambda i: labels.get(i, i),
            help="System prompt templates stored under prompts/agent/versions/",
        )
    with c2:
        if st.button("Set as active version", width="stretch", key="agent_set_active"):
            set_active(selected)
            st.toast(f"Active prompt → {selected}", icon="✅")
            st.success(f"Active prompt → {selected}")
            st.rerun()

    prompt_body = read_prompt(selected)
    with st.expander("Edit system prompt template", expanded=False):
        edited = st.text_area(
            "Prompt body (Markdown)",
            value=prompt_body,
            height=280,
            key=f"prompt_body_{selected}",
        )
        if st.button("Save edits to this version", width="stretch", key="agent_save_edits"):
            update_version(selected, edited)
            st.toast("Prompt saved", icon="💾")
            st.success("Saved.")

        st.markdown('<p class="action-hint">Or duplicate into a new version:</p>', unsafe_allow_html=True)
        n1, n2 = st.columns([2, 1], vertical_alignment="bottom", gap="medium")
        with n1:
            new_name = st.text_input(
                "New version name",
                value=f"{selected}_copy",
                key=f"agent_new_name_{selected}",
            )
        with n2:
            if st.button("Save as new version", width="stretch", key="agent_save_new"):
                vid = save_new_version(edited, name=new_name or selected, make_active=True)
                st.toast(f"Created {vid}", icon="✨")
                st.success(f"Created {vid}")
                st.rerun()

        d1, d2 = st.columns([1, 1], vertical_alignment="bottom", gap="medium")
        with d1:
            st.download_button(
                "Download this prompt (.md)",
                data=edited.encode("utf-8"),
                file_name=f"{selected}.md",
                mime="text/markdown",
                width="stretch",
            )
        with d2:
            uploaded_prompt = st.file_uploader(
                "Upload prompt (.md / .txt)",
                type=["md", "txt"],
                key="agent_prompt_upload",
            )
        if uploaded_prompt is not None:
            if st.button("Import uploaded prompt", width="stretch", key="agent_import_prompt"):
                vid = import_prompt_bytes(
                    uploaded_prompt.getvalue(),
                    filename=uploaded_prompt.name,
                    make_active=True,
                )
                st.toast(f"Imported as {vid}", icon="📥")
                st.success(f"Imported as {vid}")
                st.rerun()

    st.markdown("### Your crawl instructions")
    seed_default = "\n".join(st.session_state.get("agent_applied_urls") or []) or (
        "https://www.insurekidsnow.gov/"
    )
    seed_text = st.text_area(
        "Seed URL(s) (optional, one per line)",
        value=seed_default,
        height=80,
    )
    goal = st.text_area(
        "Prompt — how should we crawl?",
        height=160,
        placeholder=(
            "Example: Find Medicaid/CHIP dentists in California near Los Angeles. "
            "Use InsureKidsNow Find-a-Dentist, plan DENTI-CAL, radius 25 miles. "
            "Do not crawl the whole sitemap — page only. Export CSV."
        ),
    )

    provider = cfg.get("llm_provider") or "anthropic"
    st.info(
        f"Using **{provider}** · model `{cfg.get('llm_model') or DEFAULT_MODELS.get(provider)}`. "
        "Change provider/key in sidebar → **LLM (Agent crawler)**."
    )

    b1, b2, b3 = st.columns(3, gap="medium")
    with b1:
        plan_btn = st.button("🧠 Generate crawl plan", type="primary", width="stretch")
    with b2:
        apply_btn = st.button("Apply plan to sidebar defaults", width="stretch")
    with b3:
        run_btn = st.button("Apply + run scrape", width="stretch")

    if plan_btn:
        if not goal.strip():
            st.error("Enter crawl instructions first.")
        elif not resolve_api_key(provider, cfg.get("llm_api_key")):
            st.error("Paste an LLM API key in the sidebar (or set it in .env).")
        else:
            seeds = [
                u.strip()
                for u in seed_text.splitlines()
                if u.strip() and not u.strip().startswith("#")
            ]
            with st.status(f"Asking {provider}…", expanded=True) as plan_status:
                try:
                    plan, raw = plan_crawl(
                        goal=goal,
                        seed_urls=seeds,
                        prompt_version_id=selected,
                        provider=provider,
                        api_key=cfg.get("llm_api_key"),
                        model=cfg.get("llm_model") or None,
                        sidebar_hint=cfg,
                    )
                    st.session_state["agent_plan"] = plan
                    st.session_state["agent_plan_raw"] = raw
                    st.session_state["agent_prompt_version"] = selected
                    plan_status.update(label="Crawl plan ready", state="complete")
                    st.toast("Crawl plan generated", icon="🧠")
                except Exception as exc:  # noqa: BLE001
                    plan_status.update(label="Plan failed", state="error")
                    st.exception(exc)

    plan = st.session_state.get("agent_plan")
    if plan:
        st.subheader("Crawl plan")
        if plan.get("reasoning"):
            st.write(plan["reasoning"])
        st.json(plan)
        st.download_button(
            "Download plan JSON",
            data=json.dumps(plan, indent=2).encode("utf-8"),
            file_name=f"crawl_plan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json",
        )
        with st.expander("Raw model output"):
            st.code(st.session_state.get("agent_plan_raw") or "", language="json")

    def _apply_and_maybe_run(do_run: bool) -> None:
        plan_local = st.session_state.get("agent_plan")
        if not plan_local:
            st.warning("Generate a plan first.")
            return
        merged = merge_plan_into_cfg(cfg, plan_local)
        urls = merged.get("urls") or [
            u.strip()
            for u in seed_text.splitlines()
            if u.strip() and not u.strip().startswith("#")
        ]
        if not urls:
            st.error("Plan has no URLs — add seed URLs or ask the model to include them.")
            return
        merged["urls"] = urls
        st.session_state["agent_applied_urls"] = urls
        # Persist dentist + key flags for next sidebar render via session overrides
        st.session_state["agent_cfg_overrides"] = {
            k: merged.get(k)
            for k in (
                "engine",
                "profile",
                "structured",
                "write_csv",
                "crawl_sitemap",
                "follow_links",
                "crawl_depth",
                "force_sitemap",
                "force_page_only",
                "max_urls",
                "dentist_state",
                "dentist_location",
                "dentist_plan",
                "dentist_radius",
                "medicare_state",
                "medicare_city",
                "medicare_limit",
                "nppes_state",
                "nppes_city",
                "nppes_postal_code",
                "nppes_taxonomy",
                "nppes_limit",
                "rpm",
                "min_delay",
                "max_delay",
                "auto_order",
            )
            if k in merged
        }
        # Adapter fields are pushed into Scrape-tab widgets on the next rerun via
        # sync_adapter_defaults_from_overrides(), which runs before those widgets
        # are instantiated. Writing session_state directly here would crash with
        # StreamlitWidgetAlreadyInstantiatedError since the Scrape tab (and its
        # adapter_* widgets) already rendered earlier in this same script run.
        st.session_state["_adapter_from_agent"] = True
        st.success(
            "Plan applied. Open **Scrape** to see seed URLs, or run from here. "
            "Note: Streamlit sidebar widgets keep their own state until you change them — "
            "running from Agent uses the merged plan directly."
        )
        st.toast("Plan applied to scrape settings", icon="✅")
        if do_run:
            with st.spinner("Running scrape from agent plan…"):
                try:
                    results = run_scrape(merged)
                    st.session_state["last_results"] = results
                    st.success(f"Done — {len(results)} page(s). See **Scrape** / **Results**.")
                except Exception as exc:  # noqa: BLE001
                    st.exception(exc)

    if apply_btn:
        _apply_and_maybe_run(False)
    if run_btn:
        _apply_and_maybe_run(True)

    results = st.session_state.get("last_results") or []
    if results and st.session_state.get("agent_plan"):
        st.markdown("### Latest scrape preview")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "url": r.get("url"),
                        "status": r.get("status_code"),
                        "blocked": r.get("blocked"),
                        "cloudflare": r.get("cloudflare"),
                        "providers": r.get("dentist_returned") or r.get("provider_count"),
                        "title": r.get("title"),
                    }
                    for r in results
                ]
            ),
            width="stretch",
        )


def page_results() -> None:
    st.markdown("## Results")
    st.caption(
        "Browse `output/<engine>/<website>/<timestamp>/`. "
        "Each scrape run is its own folder — older runs stay intact."
    )

    # Prefer engine with the newest site folder (by mtime)
    default_idx = 0
    newest_mtime = -1.0
    for i, name in enumerate(ENGINE_FOLDERS):
        for site in list_site_folders(name):
            mt = site.stat().st_mtime
            if mt > newest_mtime:
                newest_mtime = mt
                default_idx = i

    engine = st.selectbox(
        "Engine",
        ENGINE_FOLDERS,
        index=default_idx,
        key="results_engine",
        help="Scrape outputs live under output/<engine>/<host>/<timestamp>/",
    )
    engine_root = OUTPUT_ROOT / engine
    sites = list_site_folders(engine)

    legacy_files = [
        p
        for p in engine_root.glob("*.json")
        if p.is_file()
        and p.name not in {"batch_summary.json", "structured.json", "sitemap_discovery.json"}
        and not p.name.endswith(".providers.json")
    ] if engine_root.exists() else []

    if not sites and not legacy_files:
        st.info(
            "No scrapes saved yet for this engine. Run a scrape first — files appear as "
            "output/%s/<website-host>/." % engine
        )
        return

    site_names = [p.name for p in sites]
    if legacy_files or (engine_root / "structured.csv").exists():
        site_names = site_names + ["(legacy flat)"]

    # Default to newest site folder (index 0 from list_site_folders)
    site_pick = st.selectbox(
        "Website",
        site_names,
        index=0,
        key=f"results_site_{engine}",
        help="One website folder at a time. This avoids showing another domain's CSV by mistake.",
    )

    if site_pick == "(legacy flat)":
        folder = engine_root
        files = [
            p for p in list_result_files(engine) if p.parent == engine_root
        ]
        discovery_path = folder / "sitemap_discovery.json"
        summary = folder / "batch_summary.json"
        structured_csv = folder / "structured.csv"
        run_pick = None
    else:
        site_dir = engine_root / site_pick
        runs = list_run_folders(site_dir)
        run_names = [p.name for p in runs]
        if run_names:
            run_pick = st.selectbox(
                "Run (timestamp)",
                run_names,
                index=0,
                key=f"results_run_{engine}_{site_pick}",
                help="Each scrape creates a new YYYYMMDD_HHMMSS folder so runs never merge.",
            )
            folder = site_dir / run_pick
        else:
            run_pick = None
            folder = site_dir
            st.caption("Legacy site folder (no timestamp). New scrapes will use dated run folders.")
        files = list_result_files(engine, site=site_pick, run=run_pick)
        discovery_path = folder / "sitemap_discovery.json"
        summary = folder / "batch_summary.json"
        structured_csv = folder / "structured.csv"

    c1, c2, c3, c4 = st.columns(4)
    try:
        rel = str(folder.relative_to(ROOT)) if folder.exists() else "missing"
    except ValueError:
        rel = str(folder)
    c1.metric("Folder", rel)
    c2.metric("JSON files", len(files))
    c3.metric("Website", site_pick)
    c4.metric("Run", run_pick or "legacy")

    if discovery_path.exists():
        disc = load_json(discovery_path)
        discovered_count = len(disc.get("final_urls") or [])
        with st.expander(f"Sitemap discovery ({discovered_count} URLs)", expanded=False):
            if disc.get("final_urls"):
                st.dataframe(
                    pd.DataFrame({"queued_url": disc["final_urls"]}),
                    width="stretch",
                    height=220,
                )

    if structured_csv.exists():
        st.markdown(f"#### Pages in **{site_pick}**")
        try:
            df = pd.read_csv(structured_csv)
            if "domain" in df.columns:
                domains = sorted({str(d) for d in df["domain"].dropna().unique()})
                st.caption("Domains in this CSV: " + ", ".join(domains))
            if "blocked" in df.columns:
                ok = int((~df["blocked"].astype(str).str.lower().isin(["true", "1"])).sum())
                bad = len(df) - ok
                if bad:
                    st.error(f"{bad}/{len(df)} pages failed/blocked. Check the error column.")
                else:
                    st.success(f"All {len(df)} pages scraped successfully.")
            st.dataframe(df, width="stretch", height=360)
            st.download_button(
                "Download structured.csv",
                data=structured_csv.read_bytes(),
                file_name=f"{engine}_{site_pick}_structured.csv".replace(" ", "_"),
                mime="text/csv",
            )
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Could not read CSV: {exc}")

    if summary.exists():
        with st.expander("batch_summary.json"):
            st.json(load_json(summary))

    if not files:
        st.warning(f"No page JSON files in {folder}.")
        return

    st.markdown("#### Inspect one page")
    options = []
    payloads_cache: dict[str, Any] = {}
    for p in files:
        data = load_json(p)
        payloads_cache[str(p)] = data
        url = data.get("url") if isinstance(data, dict) else None
        blocked = data.get("blocked") if isinstance(data, dict) else None
        flag = "FAIL" if blocked else "OK"
        options.append(f"[{flag}] {url or p.name}  ·  {p.name}")

    choice = st.selectbox("Result file", options, key=f"results_file_{engine}_{site_pick}")
    path = files[options.index(choice)]
    payload = payloads_cache[str(path)]
    st.markdown(f"**File:** {path}")

    providers_path = path.with_name(path.stem + ".providers.csv")
    if providers_path.exists():
        st.download_button(
            "Download providers CSV",
            data=providers_path.read_bytes(),
            file_name=providers_path.name,
            mime="text/csv",
        )

    if isinstance(payload, list):
        st.dataframe(pd.DataFrame(payload), width="stretch")
    elif isinstance(payload, dict):
        if payload.get("blocked") or payload.get("status_code") in (0, 403, 503):
            st.error(
                "This scrape failed or was blocked. "
                f"Error: {payload.get('error') or 'see Attempts'}"
            )
            if payload.get("attempts"):
                with st.expander("Why each engine failed", expanded=True):
                    for a in payload["attempts"]:
                        st.markdown(
                            f"- **{a.get('engine')}**: status={a.get('status_code')}, "
                            f"blocked={a.get('blocked')}, {(a.get('error') or '')[:200]}"
                        )
        render_payload(payload, download_key=f"results_{path.stem}")

    html_path = path.with_suffix(".html")
    csv_path = path.with_suffix(".csv")
    d1, d2 = st.columns(2)
    if html_path.exists():
        with d1:
            st.download_button(
                "Download HTML",
                data=html_path.read_bytes(),
                file_name=html_path.name,
                mime="text/html",
            )
        with st.expander("HTML preview (first 8KB)"):
            html = html_path.read_text(encoding="utf-8", errors="replace")
            st.code(html[:8000], language="html")
    if csv_path.exists():
        with d2:
            st.download_button(
                "Download CSV",
                data=csv_path.read_bytes(),
                file_name=csv_path.name,
                mime="text/csv",
            )


def page_profiles() -> None:
    st.header("Extract profiles")
    st.caption(
        "Each site has different HTML. Define which fields to pull (name, phone, tags, …) "
        "and how (CSS selector, meta tag, JSON-LD). Saved profiles appear in the sidebar dropdown."
    )

    names = available_profiles() or ["generic"]
    preferred = st.session_state.get("selected_profile")
    idx = names.index(preferred) if preferred in names else (names.index("generic") if "generic" in names else 0)

    c1, c2 = st.columns([3, 1], vertical_alignment="bottom", gap="medium")
    with c1:
        selected = st.selectbox("Profile to edit", names, index=idx, key="profiles_tab_select")
    with c2:
        if st.button("Use this profile on Scrape", width="stretch"):
            st.session_state["profile_force_select"] = selected
            st.session_state["selected_profile"] = selected
            st.toast(f"Using profile · {selected}", icon="📌")
            st.success(f"Sidebar switched to **{selected}**.")
            st.rerun()

    try:
        base = load_profile(selected)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not load profile: {exc}")
        return

    description = st.text_input(
        "Description",
        value=base.get("description") or "",
        key=f"prof_desc_{selected}",
    )

    st.subheader("Fields table")
    st.info(
        "Uncheck **include** for fields you do not want (or delete the row). "
        "Only checked rows are saved. Highlighting a row does **not** remove others."
    )
    rows = profile_fields_to_rows(base)
    edited = st.data_editor(
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(
            [
                {
                    "include": True,
                    "key": "links",
                    "type": "list",
                    "kind": "css",
                    "target": "a[href]",
                    "attr": "href",
                    "many": True,
                    "extra_sources": 0,
                }
            ]
        ),
        num_rows="dynamic",
        width="stretch",
        key=f"prof_table_{selected}",
        column_config={
            "include": st.column_config.CheckboxColumn(
                "Include",
                help="Uncheck to drop this field from the saved profile",
                default=True,
            ),
            "key": st.column_config.TextColumn("Field key", help="Output column name, e.g. provider_name"),
            "type": st.column_config.SelectboxColumn(
                "Type", options=["text", "list", "tags", "number"], required=True
            ),
            "kind": st.column_config.SelectboxColumn(
                "Source kind",
                options=["css", "meta", "jsonld", "regex_page", "url", "const"],
                required=True,
            ),
            "target": st.column_config.TextColumn(
                "Target", help="CSS selector · meta name · Type.path for jsonld"
            ),
            "attr": st.column_config.TextColumn("Attr (css)", help="text, href, or HTML attribute"),
            "many": st.column_config.CheckboxColumn("Many?", help="Collect multiple matches"),
            "extra_sources": st.column_config.NumberColumn(
                "Extra fallbacks",
                disabled=True,
                help="Extra sources kept from JSON (edit in Advanced JSON)",
            ),
        },
    )

    row_list = edited.to_dict(orient="records") if hasattr(edited, "to_dict") else list(edited)
    built_fields = rows_to_profile_fields(row_list, existing=base)
    included_keys = [f.get("key") for f in built_fields]
    skipped = [
        str(r.get("key"))
        for r in row_list
        if r.get("include") is False and str(r.get("key") or "").strip()
    ]

    st.markdown(f"**Will save these fields:** `{', '.join(included_keys) or '(none)'}`")
    if skipped:
        st.caption(f"Excluded (unchecked): {', '.join(skipped)}")

    with st.expander("Advanced: full profile JSON", expanded=False):
        st.caption("Only use this if you need extra fallback sources. Prefer the table + Include checkboxes.")
        json_text = st.text_area(
            "Profile JSON (from current table)",
            value=json.dumps(
                {
                    "name": selected,
                    "description": description,
                    "fields": built_fields,
                },
                indent=2,
            ),
            height=360,
            key=f"prof_json_view_{selected}_{len(included_keys)}",
        )
        use_json = st.checkbox("Save using Advanced JSON instead of the table", value=False)

    save_name = st.text_input(
        "Save as profile name",
        value=selected,
        help="Use a new name (e.g. insurekidsnow) to keep the original untouched.",
    )

    b1, b2 = st.columns(2, gap="medium")
    with b1:
        if st.button("💾 Save profile", type="primary", width="stretch"):
            try:
                if use_json:
                    payload = json.loads(json_text)
                else:
                    payload = {
                        "name": save_name.strip() or selected,
                        "description": description,
                        "fields": built_fields,
                    }
                if not (payload.get("fields") or []):
                    st.error("No fields included — check at least one Include box.")
                else:
                    errs = validate_profile(payload)
                    if errs:
                        st.error("Validation: " + "; ".join(errs))
                    else:
                        path = save_profile(payload, name=save_name.strip() or selected)
                        st.session_state["profile_force_select"] = path.stem
                        st.session_state["selected_profile"] = path.stem
                        for k in list(st.session_state.keys()):
                            if str(k).startswith(f"prof_table_{path.stem}"):
                                del st.session_state[k]
                        st.toast(f"Saved profile · {path.stem}", icon="💾")
                        st.success(
                            f"Saved `{path}` with fields: "
                            + ", ".join(f.get("key") for f in payload.get("fields") or [])
                            + f" — sidebar set to **{path.stem}**."
                        )
                        st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.exception(exc)
    with b2:
        st.download_button(
            "Download JSON",
            data=json.dumps(
                {
                    "name": save_name.strip() or selected,
                    "description": description,
                    "fields": built_fields,
                },
                indent=2,
            ).encode("utf-8"),
            file_name=f"{(save_name or selected).strip()}.json",
            mime="application/json",
            width="stretch",
        )

    st.markdown('<p class="action-hint">Import a profile from JSON:</p>', unsafe_allow_html=True)
    u1, u2 = st.columns([2, 1], vertical_alignment="bottom", gap="medium")
    with u1:
        uploaded = st.file_uploader("Upload profile JSON", type=["json"], key="profile_upload")
    with u2:
        if uploaded is not None and st.button("Import upload", width="stretch"):
            try:
                payload = json.loads(uploaded.getvalue().decode("utf-8"))
                path = save_profile(payload, name=payload.get("name") or Path(uploaded.name).stem)
                st.session_state["profile_force_select"] = path.stem
                st.session_state["selected_profile"] = path.stem
                st.toast(f"Imported · {path.stem}", icon="📥")
                st.success(f"Imported `{path.name}` — sidebar set to **{path.stem}**.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.exception(exc)

    st.markdown(
        """
**Quick examples**

| key | kind | target |
|-----|------|--------|
| `provider_name` | css | `.company-name, h1` |
| `phone` | css | `a[href^='tel:']` (attr=`href`) |
| `encoded_tags` | css | `[data-tag]` (type=`tags`, many ✓) |
| `meta_description` | meta | `description` |
"""
    )


def page_help() -> None:
    st.header("Help — parameters & workflows")
    st.caption("Point-by-point reference. Sidebar ? icons show the short form of these texts.")

    for section in HELP_SECTIONS:
        st.subheader(section["title"])
        st.markdown(section["body"])

    st.subheader("Every sidebar parameter")
    for key, meta in PARAM_HELP.items():
        st.markdown(f"**`{key}`** — {meta.get('short', '')}")
        st.markdown(meta.get("long") or "")
        st.divider()

    st.subheader("CLI reminders")
    st.code("streamlit run app.py", language="bash")
    st.code(
        "python main.py playwright https://www.insurekidsnow.gov/find-a-dentist "
        '--dentist-state CA --dentist-location "Los Angeles, CA" --csv',
        language="bash",
    )


def main() -> None:
    inject_ui_theme()
    render_hero()

    tab_scrape, tab_agent, tab_profiles, tab_results, tab_help = st.tabs(
        ["Scrape", "Agent", "Profiles", "Results", "Help"]
    )
    cfg = sidebar_config()

    with tab_scrape:
        page_scrape(cfg)
    with tab_agent:
        page_agent(cfg)
    with tab_profiles:
        page_profiles()
    with tab_results:
        page_results()
    with tab_help:
        page_help()


if __name__ == "__main__":
    main()
