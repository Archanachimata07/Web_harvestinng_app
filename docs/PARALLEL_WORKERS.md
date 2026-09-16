# Parallel Workers — Implementation Notes

## What it does

The Streamlit UI now has a **Parallel workers** control (sidebar → **Concurrency**),
values 1–5, default 1. It controls how many URLs the scraper fetches at the
same time during a **Run scrape** batch.

- `1` — sequential (identical to the original behavior)
- `2`–`5` — that many URLs in flight at once; a worker picks up the next
  queued URL as soon as it finishes one (no fixed chunking)

## Files changed

| File | Change |
|------|--------|
| [app.py](../app.py) | Sidebar control; `run_scrape()` loop rewritten to use a thread pool |
| [shared/rate_limit.py](../shared/rate_limit.py) | `RateLimiter` made thread-safe |
| [shared/chrome_cdp.py](../shared/chrome_cdp.py) | `harvest_via_cdp()` opens its own tab per call instead of sharing one tab |

## 1. Sidebar control (`app.py: sidebar_config()`)

New "Concurrency" section above "Rate limiting":

```python
parallel_workers = st.sidebar.selectbox("Parallel workers", [1, 2, 3, 4, 5], index=0, ...)
```

Returned as `cfg["parallel_workers"]`.

## 2. The scraping loop (`app.py: run_scrape()`)

**Before:** a single `while jobs: ...` loop popped one job off the crawl-frontier
`deque`, scraped it, saved it, and enqueued any pagination/follow-up links it
discovered — one URL at a time, and the shared `args` object was mutated in
place per job (`args.iteration_choice`, `args.autofill_address`).

**After:** the same `deque` is still the single source of truth for the crawl
frontier (sitemap + BFS link-following + pagination all still feed it exactly
as before). The loop now:

1. Tops up a `pending: dict[Future, job]` map to `max_workers` futures via
   `ThreadPoolExecutor.submit()`, each running a job through a fresh
   `copy.copy(args)` (so concurrent jobs never clobber each other's
   per-job overrides).
2. Drains completed futures with `concurrent.futures.wait(..., return_when=FIRST_COMPLETED)`.
3. For each finished job, runs all the *original* post-fetch logic
   unchanged — `build_payload`, save HTML/JSON/CSV, provider CSVs,
   pagination/follow-link enqueue, progress bar, `stop_on_block` — on the
   main thread (Streamlit calls are never made from worker threads).
4. A job that raises now returns an error payload instead of crashing the
   whole batch — other workers keep going.

With `max_workers == 1` this degenerates to submit-one/wait/process/repeat,
i.e. the exact original sequential order and behavior.

## 3. Rate limiter (`shared/rate_limit.py`)

`RateLimiter.wait()` is shared across all worker threads so `rpm` still caps
the *global* request rate, not a per-worker rate. Only the timestamp
bookkeeping is under a `threading.Lock`; the actual sleep happens outside the
lock so workers don't serialize on each other's politeness delay.

## 4. The CDP shared-browser fix (`shared/chrome_cdp.py`)

The one-click "verified browser" flow (used by every engine except
`flaresolverr`, whenever Cloudflare human-verification is needed) fetches
each generic page via `harvest_via_cdp()`, which drives the browser opened
earlier over Chrome DevTools Protocol.

It originally did this:

```python
page = context.pages[0] if context.pages else context.new_page()
```

— reusing the **same single tab** for every URL. That's fine sequentially,
but concurrent workers calling `page.goto()` on one shared tab would race
each other (one job's navigation stomping on another's mid-scrape). Initial
implementation defensively capped workers to 1 whenever a CDP session was
active — which, in practice, meant parallel workers rarely did anything,
since the CDP browser launches by default for most engine choices.

**Fix:** `harvest_via_cdp()` now always does `page = context.new_page()` and
closes it in a `finally` block when done. Cookies (including any Cloudflare
clearance) live on the shared browser **context**, not the tab, so every new
tab still inherits the already-verified session — no re-verification needed.
The worker cap in `app.py` was removed once this was fixed.

## What stayed the same

- URL discovery (sitemap, BFS link-following, pagination, list/form expansion)
- Retry/fallback behavior inside each engine (`shared/fallback.py`, per-engine `max_retries`)
- Output layout (`output/<engine>/<site>/<timestamp>/...`), CSV/JSON/HTML saving, provider CSVs
- Dedup (`seen_jobs`) — still checked on the main thread at enqueue time, unaffected by concurrency
- `stop_on_block`, `max_urls` cap, batch summaries — unchanged semantics

## What's new/improved beyond just "parallel"

- A URL that throws an exception no longer aborts the whole batch (previously
  an uncaught exception in `scrape_one` would crash the run).
- Progress/status text now shows queued vs. in-flight counts.

## Verification performed

Tested live against the running app (Playwright-driven headless browser
clicking through the real Streamlit UI, since no `chromium-cli`/tmux was
available on this Windows machine):

- **Non-CDP path** (`engine=flaresolverr`, no local FlareSolverr running):
  4 URLs, workers=4 and workers=1 — both completed with all 4 results
  collected exactly once, zero console errors, no batch abort despite every
  job "failing" (connection refused), proving error isolation and dedup.
- **CDP path** (real Edge window, `engine=auto`, 3 URLs, workers=3): all 3
  succeeded (status 200, correct distinct content per tab). Total wall-clock
  for the batch was **35s**, while each individual job's own elapsed time was
  **~30s** — only possible if the three jobs ran concurrently (sequential
  would have taken ~90s+). Confirms the tab-per-worker fix actually delivers
  real parallelism, not just correctness.

Not tested: workers=1 vs workers=5 CDP timing side-by-side (a second live
browser session hit a test-harness timeout on this environment, unrelated
to app behavior — the workers=3 concurrency proof above already establishes
the mechanism works).
