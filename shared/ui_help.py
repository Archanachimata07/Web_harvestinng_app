"""Central help copy for sidebar tooltips and the Help page."""

from __future__ import annotations

# Each key maps to a short tooltip (Streamlit help=) and a longer Help-page blurb.
PARAM_HELP: dict[str, dict[str, str]] = {
    "engine": {
        "short": "Which fetch engine to use. auto tries several in order until one succeeds.",
        "long": (
            "Selects the HTTP/browser backend. "
            "`cloudscraper` = light TLS/JS bypass; "
            "`playwright` = real Chromium/Chrome (best for modern Cloudflare); "
            "`flaresolverr` = Docker browser API; "
            "`auto` = try engines in Auto engine order until one returns a usable page."
        ),
    },
    "profile": {
        "short": "Which extract template to use. Edit fields per site in the Profiles tab.",
        "long": (
            "JSON profile under `profiles/` defining which fields to pull (CSS, meta, JSON-LD). "
            "Sites differ — use the **Profiles** tab to add keys (e.g. phone, NPI, price), "
            "set selectors, Save / Save as, download or upload. Then pick the profile here."
        ),
    },
    "crawl_sitemap": {
        "short": "If the site publishes sitemap.xml / robots.txt, collect those page URLs first.",
        "long": (
            "Sitemap discovery is optional extra URLs. If the sitemap is only indexes, "
            "or Cloudflare blocks XML, the crawler still follows in-site links from the live page."
        ),
    },
    "follow_links": {
        "short": "After each page, queue same-site links up to crawl depth and max pages.",
        "long": (
            "Works on any website: nav, cards, listings, form actions. "
            "This is how you crawl past the homepage when there is no usable sitemap."
        ),
    },
    "crawl_depth": {
        "short": "1 = seed only. 2 = seed + its links. 3 = one more hop. Capped by Max pages.",
        "long": (
            "Breadth-first same-site crawl. Depth 3 and Max pages 10 means up to 10 pages "
            "within 2 hops of the seed (depth is 1-based hops from the seed URL)."
        ),
    },
    "force_sitemap": {
        "short": "Also expand sitemaps when the seed URL is a deep page, not only for site roots.",
        "long": (
            "Forces sitemap discovery even if the seed is a deep path "
            "(e.g. https://site.com/city/page). Useful when you want a crawl starting from a non-root URL."
        ),
    },
    "force_page_only": {
        "short": "Scrape only the seed URL(s). Disables all sitemap expansion.",
        "long": (
            "Ignores Auto-crawl sitemap and Force sitemap. Only the URLs you pasted are fetched. "
            "InsureKidsNow dentist search also forces page-only mode."
        ),
    },
    "max_urls": {
        "short": "Hard cap on how many pages to scrape in this run.",
        "long": (
            "Stops the crawl after this many pages, even if more links or sitemap URLs remain. "
            "Default 50. Lower for tests; raise carefully."
        ),
    },
    "max_sitemaps": {
        "short": "How many leaf sitemap files (urlsets with page URLs) to open.",
        "long": (
            "Index-only sitemap files are walked without counting against this cap, "
            "so large sites still reach real page URLs."
        ),
    },
    "paginate": {
        "short": "Follow 'next page' links on listing pages (rel=next, Next/» links, numbered pagination, ?page=N).",
        "long": (
            "Complements sitemap discovery and in-site link crawling: after each page, looks for "
            "the listing's next-page link (rel=\"next\", a 'Next'/'»'/'older posts' link, the link "
            "right after the current page in a numbered pager, or a ?page=/p= query bump) and "
            "queues it. Detected independently per page — a paginated blog or search-results list "
            "gets walked page by page even if sitemap/link-crawl never reaches page 2+."
        ),
    },
    "max_pages": {
        "short": "Max pagination hops to follow per listing (still capped by Max pages to scrape).",
        "long": (
            "Limits how many 'next page' hops a single listing chain can take, so a very long "
            "paginated list doesn't consume the whole Max pages to scrape budget by itself."
        ),
    },
    "pagination_selector": {
        "short": "Optional CSS selector for the 'next page' link (overrides auto-detection).",
        "long": (
            "Use when auto-detection picks the wrong element or misses a site's custom pager, "
            "e.g. `a.pagination-next` or `a[aria-label='Next page']`."
        ),
    },
    "sitemap_urls": {
        "short": "Paste explicit sitemap.xml URLs (one per line). Skips auto-discovery when set.",
        "long": (
            "If you already know the sitemap URL(s), paste them here. "
            "When any custom sitemap URL or upload is present, robots.txt auto-discovery is skipped."
        ),
    },
    "sitemap_files": {
        "short": "Upload local sitemap XML or .gz files instead of fetching them from the web.",
        "long": (
            "Upload sitemap XML / compressed .gz from disk. Combined with Sitemap URLs; "
            "also skips auto-discovery."
        ),
    },
    "structured": {
        "short": "Extract structured fields (title, h1, CTAs, FAQs, profile fields) into JSON/CSV.",
        "long": (
            "Runs the metadata profile extractor and writes richer JSON. "
            "Implied automatically when Write CSV is on or a non-generic profile is selected."
        ),
    },
    "write_csv": {
        "short": "Also write a flat CSV row (and batch structured.csv for multi-URL runs).",
        "long": (
            "Saves CSV alongside JSON/HTML. For dentist searches, providers are written to a separate "
            "`*.providers.csv` file."
        ),
    },
    "adapter_page_harvest": {
        "short": "Also scrape live page HTML when a site adapter runs (title/meta/profile fields).",
        "long": (
            "Site adapters collect structured listings (hospitals, NPIs, dentists). "
            "With this on (default), the app also fetches the landing page HTML and runs "
            "your extract profile so you get full-page text fields plus the providers table."
        ),
    },
    "extract_links": {
        "short": "When structured extract is off, still collect page hyperlinks.",
        "long": (
            "Only applies to non-structured enrich mode. Structured mode already collects links "
            "via the profile when configured."
        ),
    },
    "stop_on_block": {
        "short": "Stop the rest of a batch if a page is Cloudflare/Akamai blocked.",
        "long": (
            "In multi-URL runs, abort after the first blocked/empty response instead of continuing."
        ),
    },
    "selector": {
        "short": "Optional CSS selector; matching element texts are stored under matches.",
        "long": (
            "Extra CSS selector applied to the HTML (e.g. `h1`, `.product-title`). "
            "Matched texts appear in the result payload as `matches`."
        ),
    },
    "output_dir": {
        "short": "Override output folder (default output/<engine>/<website>/<timestamp>/).",
        "long": (
            "Leave blank to use `output/playwright/www.example.com/20260811_093812/`. "
            "Each scrape run gets a new timestamp folder so files are never merged. "
            "A custom path still gets `<host>/<timestamp>` underneath it."
        ),
    },
    "rpm": {
        "short": "Max requests per minute (0 = unlimited beyond min/max delay).",
        "long": (
            "Rate limiter ceiling. Example: 6 ≈ one request every 10 seconds. "
            "Combine with Min/Max delay for politeness."
        ),
    },
    "min_delay": {
        "short": "Minimum random wait (seconds) between requests.",
        "long": "Lower bound of the random sleep inserted between scrapes.",
    },
    "max_delay": {
        "short": "Maximum random wait (seconds) between requests.",
        "long": "Upper bound of the random sleep. Should be ≥ Min delay.",
    },
    "proxy": {
        "short": "OPTIONAL. HTTP(S) proxy only if you already use one. Leave blank for normal home/office internet.",
        "long": (
            "Not required for most scrapes (including InsureKidsNow + Playwright). "
            "Use only if your company requires a proxy, you want a fixed exit IP, or a site blocks your home IP. "
            "Format: `http://user:pass@host:port`. You get this from your IT team or a proxy vendor — "
            "the scraper does not create a proxy for you. Prefer storing it in `.env` as PROXY_URL."
        ),
    },
    "captcha_provider": {
        "short": "OPTIONAL. Only for cloudscraper when a CAPTCHA appears. Leave blank unless you subscribe to a solver.",
        "long": (
            "Not needed for Playwright or FlareSolverr in most cases. "
            "cloudscraper can optionally call a paid CAPTCHA-solving service (2captcha, anticaptcha, etc.) "
            "when Cloudflare shows a visual CAPTCHA it cannot pass alone. "
            "You must already have an account with that vendor; pick their name here and paste their API key. "
            "If you never bought a CAPTCHA service, leave this empty."
        ),
    },
    "captcha_api_key": {
        "short": "OPTIONAL. API key from your CAPTCHA vendor account. Leave blank if unused.",
        "long": (
            "Only used with CAPTCHA provider above. Get the key from the vendor dashboard "
            "(e.g. 2captcha.com → settings). Never required for dentist search or typical Playwright crawls."
        ),
    },
    "browser": {
        "short": "cloudscraper browser fingerprint (chrome or firefox).",
        "long": "Affects TLS/JA3-style fingerprinting cloudscraper presents to the target.",
    },
    "platform": {
        "short": "OS platform string for the cloudscraper fingerprint.",
        "long": "Paired with Browser fingerprint (windows, linux, darwin, android, ios).",
    },
    "delay": {
        "short": "Seconds cloudscraper waits for JS challenge solving.",
        "long": "Increase on slow challenges; decrease for simple sites.",
    },
    "retries": {
        "short": "Retry count per engine attempt on transient failures.",
        "long": "Applies to cloudscraper / Playwright / FlareSolverr launch or fetch retries.",
    },
    "timeout": {
        "short": "HTTP timeout in seconds for cloudscraper and sitemap fetches.",
        "long": "Network read/connect timeout for non-browser HTTP calls.",
    },
    "interpreter": {
        "short": "Optional JS interpreter for cloudscraper challenges (native/nodejs/js2py).",
        "long": "Leave blank for default. Use nodejs if native challenge solving fails.",
    },
    "debug": {
        "short": "Verbose cloudscraper debug logging to the console.",
        "long": "Useful when diagnosing challenge loops; noisy in production.",
    },
    "headed": {
        "short": "Show the Playwright browser window instead of headless mode.",
        "long": (
            "Helps debug form fills and bot walls. Slower and needs a display. "
            "Also used by InsureKidsNow dentist search."
        ),
    },
    "wait_human": {
        "short": "Pause while you complete human/bot verification in the open browser.",
        "long": (
            "Required for sites like DoorDash that show a check in a normal browser. "
            "Enable Show browser + this option, then pass the check in the Chrome window "
            "before the timer ends. Pair with a reusable browser profile so later URLs "
            "reuse cookies."
        ),
    },
    "wait_human_seconds": {
        "short": "How long to keep the browser open for you to pass the bot check.",
        "long": "Default 120s. Increase if the challenge is slow. Scraping continues once the page looks real.",
    },
    "browser_profile": {
        "short": "Persistent browser profile folder (saves cookies after you pass a check).",
        "long": (
            "Playwright launches Chrome with this user-data dir so cookies/localStorage "
            "survive across URLs and runs. Clear the folder to reset a poisoned session."
        ),
    },
    "settle_ms": {
        "short": "Extra wait after navigation for JS/challenges to finish (milliseconds).",
        "long": "Playwright settle time after goto before reading HTML. Raise for SPAs.",
    },
    "timeout_ms": {
        "short": "Playwright / FlareSolverr navigation timeout in milliseconds.",
        "long": "How long to wait for page load / FlareSolverr solve before failing.",
    },
    "flaresolverr_url": {
        "short": "FlareSolverr HTTP API endpoint (default http://localhost:8191/v1).",
        "long": (
            "Requires Docker: `docker compose up -d`. "
            "Point here if FlareSolverr runs on another host."
        ),
    },
    "auto_order": {
        "short": "Comma-separated engine order for auto mode.",
        "long": (
            "Example: `cloudscraper,playwright,flaresolverr`. "
            "First engine that returns a non-blocked page wins."
        ),
    },
    "dentist_state": {
        "short": "US state code (e.g. CA) for InsureKidsNow Find-a-Dentist search.",
        "long": (
            "Shown on the **Scrape** tab as a site adapter when the seed URL matches "
            "InsureKidsNow Find-a-Dentist (not in the global sidebar). "
            "When State + Location are both set, Playwright fills the form and captures "
            "`/ikn-custom/find-dentist/search`. See https://www.insurekidsnow.gov/"
        ),
    },
    "dentist_location": {
        "short": "City/address for dentist search. Prefer 'Los Angeles, CA' over bare ZIP.",
        "long": (
            "InsureKidsNow geocoding often rejects bare ZIP codes (`STD002`). "
            "Use city + state, e.g. `Los Angeles, CA`."
        ),
    },
    "dentist_plan": {
        "short": "Optional benefit plan name/substring (default: first plan for the state).",
        "long": (
            "Matched against plans loaded after choosing a state "
            "(e.g. `DENTI-CAL`). Leave blank to pick the first available plan."
        ),
    },
    "dentist_radius": {
        "short": "Optional search radius in miles (e.g. 10, 25).",
        "long": "Maps to the form's radius dropdown when present.",
    },
    "headers_text": {
        "short": "Extra HTTP headers, one per line as Key: Value.",
        "long": (
            "Merged into cloudscraper / Playwright requests. "
            "Example: `Accept-Language: en-US`."
        ),
    },
    "llm_provider": {
        "short": "Which LLM API to use for the Agent crawler planner.",
        "long": (
            "Supported: Anthropic Claude, OpenAI, Google Gemini. "
            "Paste the matching API key below. Keys stay in session / optional .env — not written to scrape output."
        ),
    },
    "llm_api_key": {
        "short": "API key for the selected LLM provider.",
        "long": (
            "Anthropic: `ANTHROPIC_API_KEY` · OpenAI: `OPENAI_API_KEY` · Gemini: `GOOGLE_API_KEY` / `GEMINI_API_KEY`. "
            "Never commit keys to git."
        ),
    },
    "llm_model": {
        "short": "Model id for the selected provider (default Claude: claude-sonnet-5).",
        "long": "Override if your account uses a different snapshot. Pick from the list or choose (custom).",
    },
}


def short(key: str) -> str:
    return PARAM_HELP.get(key, {}).get("short", "")


def long(key: str) -> str:
    return PARAM_HELP.get(key, {}).get("long", PARAM_HELP.get(key, {}).get("short", ""))


HELP_SECTIONS: list[dict[str, str]] = [
    {
        "title": "Quick start",
        "body": (
            "1. Open the **sidebar** and pick an **Engine** (start with `auto` or `playwright`).\n"
            "2. Paste seed URL(s) on the **Scrape** tab.\n"
            "3. Click **Run scrape**.\n"
            "4. Review output under **Results** (`output/<engine>/`).\n"
            "5. For natural-language crawl plans, use the **Agent** tab with an LLM key."
        ),
    },
    {
        "title": "Engines",
        "body": (
            "- **cloudscraper** — Fast HTTP client; good for light Cloudflare.\n"
            "- **playwright** — Real browser; best for modern CF / JS-heavy sites / dentist form.\n"
            "- **flaresolverr** — Browser in Docker; needs `docker compose up -d`.\n"
            "- **auto** — Tries engines in **Auto engine order** until one works."
        ),
    },
    {
        "title": "Sitemap behavior",
        "body": (
            "- Site root (`https://example.com/`) → auto-discover sitemaps when Auto-crawl is on.\n"
            "- Deep URL → that page only (unless Force sitemap).\n"
            "- Custom sitemap URLs / uploads → use those; skip robots discovery.\n"
            "- **Page only** → never expand sitemaps."
        ),
    },
    {
        "title": "InsureKidsNow dentist search",
        "body": (
            "The Find-a-Dentist page is an empty form in static HTML. Live providers load after a "
            "browser POST to `/ikn-custom/find-dentist/search` (Akamai). "
            "Fill **State code** + **Location** in the sidebar (or ask the Agent). "
            "Prefer `City, ST`. Outputs: `*.providers.json` and `*.providers.csv`. "
            "**FactID** is InsureKidsNow’s internal row id, not an NPI."
        ),
    },
    {
        "title": "Extract profiles (per-site fields)",
        "body": (
            "- Open the **Profiles** tab to edit which fields are extracted.\n"
            "- Add rows: field key (e.g. `phone`), source kind (`css` / `meta` / `jsonld`), and target selector.\n"
            "- **Save as** a new name for each site (e.g. `insurekidsnow`, `zomato`).\n"
            "- Download / upload JSON to share versions.\n"
            "- Pick the profile in the sidebar before scraping."
        ),
    },
    {
        "title": "Proxy & CAPTCHA (usually skip)",
        "body": (
            "- **You do not need these** for normal use (Playwright, Agent crawler, InsureKidsNow dentist search).\n"
            "- **Proxy URL** — only if IT or a proxy vendor already gave you one "
            "(`http://user:pass@host:port`). The app does not sell or invent proxies.\n"
            "- **CAPTCHA provider / key** — only if you already pay 2captcha (or similar) "
            "and cloudscraper hits a visual CAPTCHA. Playwright usually does not need this.\n"
            "- If you do not know what to put here: **leave blank**."
        ),
    },
    {
        "title": "Agent crawler (LLM)",
        "body": (
            "Describe how you want to crawl in plain language. The selected **prompt version** "
            "(system template) plus your instructions are sent to Claude / OpenAI / Gemini. "
            "The model returns a JSON crawl plan you can review, download, apply, and run. "
            "Prompt templates are versioned under `prompts/agent/` — download, upload, or save new versions."
        ),
    },
    {
        "title": "Security",
        "body": (
            "- API keys and CAPTCHA keys are not written into scrape HTML.\n"
            "- Prefer `.env` for secrets.\n"
            "- Respect site Terms of Service and robots rules; rate-limit aggressively on gov sites."
        ),
    },
]
