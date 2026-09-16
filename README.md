# Cloudflare Web Scraping Toolkit — How to Use

Scrape Cloudflare-protected sites with **3 engines**, **auto fallback**, **sitemap crawling**, **structured CSV/JSON**, **rate limits**, a **Streamlit UI**, and an optional **scheduler**.

---

## Quick start (2 minutes)

```powershell
cd C:\Users\HP\Desktop\cloudflare_webscrapping
.\.venv\Scripts\activate

# First time only:
pip install -r requirements.txt
playwright install chromium firefox

# Optional (for FlareSolverr engine):
# Start Docker Desktop first, then:
docker compose up -d

# Web UI (easiest)
streamlit run app.py
# → open http://localhost:8501
```

Or use the CLI:

```powershell
python main.py playwright https://www.zomato.com/ --no-sitemap --structured --csv
```

---

## What you can do

| Feature | Description |
|--------|-------------|
| **Engines** | `cloudscraper`, `playwright`, `flaresolverr`, or `auto` (tries all) |
| **Sitemap crawl** | Homepage auto-discovers sitemap → scrapes up to N pages |
| **Structured extract** | title, h1, CTAs, FAQs, links → JSON + CSV |
| **Dentist search** | InsureKidsNow form-fill + AJAX provider capture (Playwright) |
| **LLM Agent** | Natural-language crawl plans (Claude / OpenAI / Gemini) + versioned prompts |
| **Streamlit UI** | Sidebar help (?), Agent tab, full Help reference, results browser |
| **Rate limits** | `--rpm`, `--min-delay`, `--max-delay` |
| **Parallel workers** | Scrape 1–5 URLs concurrently (Streamlit sidebar → Concurrency). See [docs/PARALLEL_WORKERS.md](docs/PARALLEL_WORKERS.md) |
| **Scheduler** | Re-run on a timer with `schedule_run.py` |

---

## Engines — which one to pick

| Engine | Best for | Needs |
|--------|----------|--------|
| `cloudscraper` | Simple / older Cloudflare | pip only |
| `playwright` | Modern Cloudflare (Zomato, DoorDash) | Chromium/Chrome (+ Firefox fallback) |
| `flaresolverr` | Same, via Docker browser | Docker Desktop + `docker compose up -d` |
| `auto` | Not sure — tries cloudscraper → playwright → flaresolverr | Depends on which succeeds |

**Tip:** For Zomato / tough sites, use **`playwright`** (and keep Google Chrome installed).  
`auto` often ends on FlareSolverr — if Docker is off, those pages fail empty.

---

## Metadata-driven extraction

Extraction is **config-driven** via JSON files in `profiles/` — not hardcoded Python.

1. Add or edit `profiles/my_site.json`
2. It appears automatically in `--profile` / Streamlit **Extract profile**
3. Define any fields you need (`provider_name`, `encoded_tags`, codes, categories, …)

```powershell
python main.py playwright https://example.com --profile custom_example --no-sitemap --csv
```

| Profile | Use |
|---------|-----|
| `generic` | Default fields + provider_name + encoded_tags |
| `doordash` | DoorDash-oriented fields |
| `custom_example` | Template — copy & edit for your site |

Schema docs: `profiles/README.md`

---

## Streamlit UI (recommended)

```powershell
.\.venv\Scripts\activate
streamlit run app.py
```

### Tabs

1. **Scrape** — paste seed URL(s), click **Run scrape**, see results below  
2. **Results** — browse `output/<engine>/<website>/`  
3. **Help** — short tips  

### Sidebar settings that matter

| Setting | What it does |
|---------|----------------|
| **Engine** | `playwright` / `auto` / etc. |
| **Auto-crawl sitemap for site roots** | ON by default for `https://site.com/` |
| **Page only** | Scrape just that URL (no sitemap) |
| **Max URLs from sitemap** | Cap (default 50) |
| **Custom sitemaps** | Paste sitemap URLs or upload XML/.gz (skips auto-discovery) |
| **Rate limiting** | RPM + delays |
| **Proxy / CAPTCHA / Playwright options** | Advanced |

### After a sitemap crawl

1. Open **Results**  
2. Set **Engine folder** to the engine you used (`auto` or `playwright`)  
3. Check:
   - **Sitemap discovery** — queued URLs  
   - **structured.csv** — all pages in one table (OK vs FAIL)  
   - Individual files like `001_www.zomato.com__abohar.json`

---

## CLI usage

### Command shape

```powershell
python main.py <engine> <url-or-file> [options]
```

### Common examples

```powershell
# Single page only (no sitemap)
python main.py playwright https://www.zomato.com/ --no-sitemap --structured --csv

# Homepage → auto sitemap crawl (max 20 pages)
python main.py playwright https://www.zomato.com/ --max-urls 20 --structured --csv --rpm 4

# Auto engine fallback + DoorDash profile
python main.py auto https://merchants.doordash.com/ --profile doordash --csv --no-sitemap

# Your own sitemap URL
python main.py playwright https://example.com --sitemap-url https://example.com/sitemap.xml --max-urls 50 --csv

# Local sitemap file
python main.py playwright https://example.com --sitemap-file .\my-sitemap.xml --max-urls 50 --csv

# Batch file of page URLs
python main.py playwright urls.txt --batch --no-sitemap --structured --csv --rpm 6
```

### Sitemap behavior

| Input | Behavior |
|-------|----------|
| Site root `https://site.com/` | Auto-discover sitemap (default) |
| Deep URL `https://site.com/city/...` | That page only |
| `--sitemap-url` / `--sitemap-file` | Use those (skip auto-discovery) |
| `--no-sitemap` | Never expand |
| `--sitemap` | Force sitemap even for deep URLs |
| `--max-urls 50` | Cap pages scraped |

Discovery is saved as `output/<engine>/<site>/sitemap_discovery.json`.

### Useful flags

| Flag | Purpose |
|------|---------|
| `--structured` / `--csv` | Extract fields + write CSV |
| `--profile generic\|doordash` | Extraction profile |
| `--rpm 6` | Max requests per minute |
| `--min-delay 1` `--max-delay 3` | Random pause between requests |
| `--settle-ms 8000` | Extra wait after load (Playwright) |
| `--proxy http://user:pass@host:port` | Proxy |
| `--stop-on-block` | Stop batch when blocked |
| `--output-dir path` | Custom output folder |

---

## Where results go

```
output/
  <engine>/                         # auto | playwright | cloudscraper | flaresolverr
    <website-host>/                 # e.g. www.insurekidsnow.gov
      find-a-dentist.html
      find-a-dentist.json
      find-a-dentist.csv
      find-a-dentist.providers.csv  # dentist search only
      sitemap_discovery.json
      structured.csv                # multi-page crawls
  test_results/
    unit/<timestamp>/               # offline test runs
    live/<timestamp>/               # --live runs
    latest/                         # most recent report copy
    runs_index.json
```

Each scrape run may create (inside the site folder):

| File | Meaning |
|------|---------|
| `sitemap_discovery.json` | URLs found from sitemap |
| `001_path.json` / `.html` / `.csv` | One scraped page |
| `*.providers.csv` | InsureKidsNow dentist rows |
| `structured.csv` | All pages for that site in one table |
| `batch_summary.json` | Full batch metadata |

**Important:** Pick **engine** then **website** in the UI **Results** tab.  
Legacy flat files under `output/<engine>/` (no site subfolder) still appear as “(legacy flat)”.

---

## InsureKidsNow dentist search

The Find-a-Dentist page is only an empty form in static HTML. Live providers load after a browser submit to `/ikn-custom/find-dentist/search` (Akamai blocks plain HTTP clients).

```powershell
python main.py playwright https://www.insurekidsnow.gov/find-a-dentist `
  --dentist-state CA `
  --dentist-location "Los Angeles, CA" `
  --dentist-plan "DENTI-CAL" `
  --csv
```

Writes the usual page HTML/JSON plus:
- `*.providers.json` — full AJAX payload (providers array)
- `*.providers.csv` — one row per dentist

**Tip:** Prefer `City, ST` for location. Bare ZIP codes often return `STD002 Location could not be determined`.

Also available in Streamlit under **InsureKidsNow dentist search**.

---

## LLM Agent crawler (Streamlit)

1. Sidebar → **LLM (Agent crawler)** → pick Claude / OpenAI / Gemini and paste API key  
   (or set `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GOOGLE_API_KEY` in `.env`).
2. Open the **Agent** tab.
3. Select or upload a **prompt version** (`prompts/agent/versions/`). Download/edit/save new versions.
4. Write instructions (e.g. InsureKidsNow dentist search for CA / Los Angeles).
5. **Generate crawl plan** → review JSON → **Apply + run scrape**.

Default template: `prompts/agent/versions/v1_default.md`.

---

## Backend tests

Suggested peer sites (catalog in `tests/insurance_sites.json`):

| Site | URL |
|------|-----|
| InsureKidsNow | https://www.insurekidsnow.gov/ |
| HealthCare.gov | https://www.healthcare.gov/ |
| Medicaid.gov | https://www.medicaid.gov/ |
| Medicare Care Compare | https://www.medicare.gov/care-compare/ |
| Covered California | https://www.coveredca.com/ |

```powershell
# Use the project venv (required — system Python often lacks bs4/pytest)
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/run_backend_tests.py

# Or let the script re-launch into .venv automatically:
python scripts/run_backend_tests.py

# Optional live HTTP smoke:
.\.venv\Scripts\python.exe scripts/run_backend_tests.py --live
```

Reports:
- `output/test_results/latest/backend_test_report.json` (+ `.md`)
- Dated: `output/test_results/unit/<timestamp>/` or `.../live/<timestamp>/`

---

## Scheduler (optional)

```powershell
# Every 30 minutes
python schedule_run.py --every 30m -- playwright https://example.com --no-sitemap --csv

# Test once
python schedule_run.py --every 10m --once -- playwright https://example.com --no-sitemap --structured
```

Stop with `Ctrl+C`.

---

## Optional `.env`

Copy `.env.example` → `.env`:

```env
PROXY_URL=http://user:pass@host:port
CAPTCHA_PROVIDER=2captcha
CAPTCHA_API_KEY=your_key
FLARESOLVERR_URL=http://localhost:8191/v1
```

---

## Project layout

```
main.py                 # CLI
app.py                  # Streamlit UI
schedule_run.py         # Interval runner
docker-compose.yml      # FlareSolverr
urls.txt                # Sample batch list
engines/                # cloudscraper / playwright / flaresolverr
shared/                 # extract, sitemap, rate limit, fallback
output/<engine>/<site>/ # Scrape results (per engine, per website)
output/test_results/    # unit|live/<timestamp>/ + latest/
docs/                   # PPTX + diagrams
```

---

## Presentation slides

```powershell
python build_presentation.py
```

Opens as `docs/Cloudflare_Scraper_Presentation.pptx` (diagrams in `docs/diagrams/`).

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Empty title / “can’t see data” | Page was **blocked**. Check `error` in JSON/CSV. Use `playwright`, or start Docker for FlareSolverr. |
| Sitemap ran but all FAIL | Discovery worked; scrape engine failed (often FlareSolverr down). Re-run with `playwright`. |
| Looking in wrong folder | Match **Results → Engine folder** to the engine you selected when scraping. |
| `ImportError: safe_stem` | Restart Streamlit after code updates; clear `__pycache__` if needed. |
| Playwright HTTP2 / Zomato errors | App tries system Chrome + Firefox fallback. Keep Chrome installed; run `playwright install chromium firefox`. |
| FlareSolverr errors | Start Docker Desktop → `docker compose up -d` → check http://localhost:8501 isn’t confused with 8191 (FlareSolverr API is **8191**). |

---

## Legal note

Only scrape sites you are allowed to access. Respect robots.txt, terms of service, and rate limits.
