"""
Engine 2: Playwright

Launches a real Chromium browser, waits for the page (and Cloudflare
challenges) to finish, then returns rendered HTML. Heavier than
cloudscraper, but much better on modern Cloudflare sites. No separate
Docker service required — only `playwright install chromium`.

For sites that force a human bot-check (DoorDash, etc.):
  - headed=True
  - wait_human_seconds>0  → keep the window open until you pass verification
  - user_data_dir set     → reuse cookies/profile on the next URLs
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shared.result import ScrapeResult, looks_blocked


@dataclass
class PlaywrightConfig:
    headless: bool = True
    timeout_ms: int = 60_000
    wait_until: str = "domcontentloaded"
    # Extra settle time after load for JS challenges / SPA hydration
    settle_ms: int = 5_000
    proxy: str | None = None
    user_agent: str | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)
    max_retries: int = 2
    retry_backoff: float = 2.0
    # Prefer installed Google Chrome when available (often works better than bundled Chromium)
    use_chrome_channel: bool = True
    # Universal adapter / page-harvest options
    wait_selector: str | None = None
    click_selector: str | None = None
    scroll_rounds: int = 0
    # Human bot-check: keep window open and poll until page looks real
    wait_human_seconds: int = 0
    # Persistent Chrome/Chromium profile so cookies survive across URLs/runs
    user_data_dir: str | None = None
    # Try to auto-click Cloudflare Turnstile "Verify you are human"
    auto_click_challenge: bool = True
    # Extra seconds to keep trying auto-click even without human-wait (headless-friendly)
    auto_challenge_seconds: int = 25
    autofill: dict[str, Any] | None = None


def _browser_args(*, headless: bool) -> list[str]:
    """Launch flags. Never pass --no-sandbox on Windows (banner + bot fingerprint)."""
    import sys

    args = [
        "--disable-blink-features=AutomationControlled",
        "--disable-dev-shm-usage",
    ]
    # Linux containers often need this; Windows headed must NOT use it.
    if sys.platform.startswith("linux"):
        args.append("--no-sandbox")
    _ = headless
    return args


# Playwright injects these by default; both scream "automated browser" to Cloudflare.
_IGNORE_DEFAULT_ARGS = ["--enable-automation", "--no-sandbox"]


class PlaywrightEngine:
    ENGINE = "playwright"

    def __init__(self, config: PlaywrightConfig | None = None) -> None:
        self.config = config or PlaywrightConfig()

    def _launch_strategies(self, playwright_api) -> list[tuple[str, Any, dict[str, Any]]]:
        """
        Return (label, browser_type, launch_kwargs) strategies to try in order.
        Sites like Zomato often break bundled Chromium HTTP/2 — disable it / use Chrome / Firefox.
        """
        common_args = [
            *_browser_args(headless=self.config.headless),
            "--disable-http2",
        ]
        strategies: list[tuple[str, Any, dict[str, Any]]] = []

        chromium_kwargs: dict[str, Any] = {
            "headless": self.config.headless,
            "args": list(common_args),
            "ignore_default_args": list(_IGNORE_DEFAULT_ARGS),
        }
        if self.config.proxy:
            chromium_kwargs["proxy"] = {"server": self.config.proxy}

        if self.config.use_chrome_channel:
            chrome_kwargs = {
                **chromium_kwargs,
                "channel": "chrome",
                "args": list(common_args),
            }
            strategies.append(("chrome-channel", playwright_api.chromium, chrome_kwargs))

        strategies.append(("chromium-no-http2", playwright_api.chromium, chromium_kwargs))

        # Plain chromium without disable-http2 (some sites prefer it)
        plain_args = _browser_args(headless=self.config.headless)
        plain = {
            "headless": self.config.headless,
            "args": plain_args,
            "ignore_default_args": list(_IGNORE_DEFAULT_ARGS),
        }
        if self.config.proxy:
            plain["proxy"] = {"server": self.config.proxy}
        strategies.append(("chromium", playwright_api.chromium, plain))

        firefox_kwargs: dict[str, Any] = {"headless": self.config.headless}
        if self.config.proxy:
            firefox_kwargs["proxy"] = {"server": self.config.proxy}
        strategies.append(("firefox", playwright_api.firefox, firefox_kwargs))

        return strategies

    def _default_user_agent(self) -> str:
        return self.config.user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )

    def _context_kwargs(self, merged_headers: dict[str, str]) -> dict[str, Any]:
        context_kwargs: dict[str, Any] = {
            "viewport": {"width": 1365, "height": 900},
            "locale": "en-US",
            "ignore_https_errors": True,
            "user_agent": self._default_user_agent(),
        }
        if merged_headers:
            context_kwargs["extra_http_headers"] = merged_headers
        return context_kwargs

    def _navigate(self, page, url: str):
        response = None
        nav_error = None
        for wait_until in (self.config.wait_until, "load", "commit"):
            try:
                response = page.goto(
                    url,
                    wait_until=wait_until,
                    timeout=self.config.timeout_ms,
                )
                nav_error = None
                break
            except Exception as exc:  # noqa: BLE001
                nav_error = exc
                continue
        if nav_error is not None and response is None:
            raise nav_error
        return response

    def _post_load_actions(self, page) -> None:
        page.wait_for_timeout(self.config.settle_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:  # noqa: BLE001
            pass

        if self.config.wait_selector:
            try:
                page.wait_for_selector(
                    self.config.wait_selector,
                    timeout=min(self.config.timeout_ms, 45_000),
                )
            except Exception:  # noqa: BLE001
                pass

        if self.config.click_selector:
            try:
                page.click(self.config.click_selector, timeout=10_000)
                page.wait_for_timeout(800)
            except Exception:  # noqa: BLE001
                pass

        for _ in range(max(0, int(self.config.scroll_rounds or 0))):
            try:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(700)
            except Exception:  # noqa: BLE001
                break

    def _try_click_cloudflare_challenge(self, page) -> bool:
        """
        Attempt to click Cloudflare Turnstile / managed-challenge widgets.
        Returns True if a click was attempted (not that Cloudflare accepted it).
        Note: DoorDash-grade Turnstile often ignores automated clicks — a real
        mouse click in the headed window is still required in those cases.
        """
        if not self.config.auto_click_challenge:
            return False

        iframe_sels = (
            "iframe[src*='challenges.cloudflare.com']",
            "iframe[src*='turnstile']",
            "iframe[title*='Cloudflare']",
            "iframe[title*='Widget containing a Cloudflare']",
            "iframe[id^='cf-chl-widget']",
        )
        inner_sels = (
            "input[type='checkbox']",
            "label",
            "[role='checkbox']",
            "body",
        )

        for iframe_sel in iframe_sels:
            try:
                frame = page.frame_locator(iframe_sel).first
                for inner in inner_sels:
                    try:
                        frame.locator(inner).first.click(timeout=1_200, force=True)
                        return True
                    except Exception:  # noqa: BLE001
                        continue
            except Exception:  # noqa: BLE001
                continue

            # Real mouse click at the iframe center (sometimes trusted more than locator.click)
            try:
                box = page.locator(iframe_sel).first.bounding_box(timeout=1_000)
                if box:
                    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                    return True
            except Exception:  # noqa: BLE001
                pass

            try:
                loc = page.locator(iframe_sel).first
                if loc.count() > 0:
                    loc.click(timeout=1_200, force=True)
                    return True
            except Exception:  # noqa: BLE001
                continue

        for text in ("Verify you are human", "Confirm you are human", "I'm human"):
            try:
                page.get_by_text(text, exact=False).first.click(timeout=1_000)
                return True
            except Exception:  # noqa: BLE001
                continue
        return False

    def _wait_for_human(self, page, status: int, html: str) -> tuple[int, str]:
        """
        Keep the browser open so the user (or auto-click) can pass verification.
        Polls until the page no longer looks blocked (and has content), or times out.
        """
        human_secs = int(self.config.wait_human_seconds or 0)
        auto_secs = int(self.config.auto_challenge_seconds or 0) if self.config.auto_click_challenge else 0
        # Always give auto-click a short window when blocked, even without human-wait.
        if human_secs <= 0 and looks_blocked(status, html):
            seconds = max(auto_secs, 8)
        else:
            seconds = max(human_secs, auto_secs if looks_blocked(status, html) else 0)

        if seconds <= 0:
            if looks_blocked(status, html):
                try:
                    self._try_click_cloudflare_challenge(page)
                    page.wait_for_timeout(3_000)
                    html = page.content() or html
                    if html and not looks_blocked(200, html):
                        status = 200
                except Exception:  # noqa: BLE001
                    pass
            return status, html

        deadline = time.time() + seconds
        last_click = 0.0
        while time.time() < deadline:
            try:
                html = page.content() or ""
            except Exception:  # noqa: BLE001
                page.wait_for_timeout(1_000)
                continue
            st = status or 200
            if html and len(html) > 1_500 and not looks_blocked(st, html):
                return (status or 200), html

            # Re-click the Turnstile widget every ~2.5s while still on the challenge.
            now = time.time()
            if self.config.auto_click_challenge and (now - last_click) >= 2.5:
                if looks_blocked(st, html) or "verify you are human" in html.lower() or "just a moment" in html.lower():
                    self._try_click_cloudflare_challenge(page)
                    last_click = now

            page.wait_for_timeout(1_000)
        try:
            html = page.content() or html
        except Exception:  # noqa: BLE001
            pass
        return status, html

    def _result_from_page(
        self,
        *,
        page,
        context,
        response,
        strategy_name: str,
        started: float,
    ) -> ScrapeResult:
        self._post_load_actions(page)
        html = page.content() or ""
        status = response.status if response else 0
        if not status and html:
            status = 200

        status, html = self._wait_for_human(page, status, html)

        if self.config.autofill and html and not looks_blocked(status, html):
            try:
                from shared.auto_fill import AutofillDefaults, apply_autofill_on_page

                defaults = AutofillDefaults.from_mapping(self.config.autofill)
                if defaults.any():
                    apply_autofill_on_page(page, defaults)
                    html = page.content() or html
                    status, html = self._wait_for_human(page, status or 200, html)
            except Exception:  # noqa: BLE001
                pass

        final_url = page.url
        cookies = {c["name"]: c["value"] for c in context.cookies()}
        resp_headers = dict(response.headers) if response else {}
        elapsed = time.perf_counter() - started
        blocked = looks_blocked(status, html) or not html
        human = int(self.config.wait_human_seconds or 0) > 0
        err = None
        if blocked:
            if human:
                err = (
                    "Still blocked/empty after human-wait window. "
                    "Pass the bot check in the browser before the timer ends, "
                    "or raise Wait human seconds / reuse the same browser profile."
                )
            else:
                err = "Cloudflare challenge/block detected or empty page"
        return ScrapeResult(
            url=final_url,
            status_code=status,
            html=html,
            headers=resp_headers,
            cookies=cookies,
            elapsed_seconds=round(elapsed, 3),
            engine=f"{self.ENGINE}:{strategy_name}",
            blocked=blocked,
            error=err,
        )

    def _get_with_persistent_profile(
        self, url: str, *, merged_headers: dict[str, str], started: float
    ) -> ScrapeResult:
        from playwright.sync_api import sync_playwright

        profile = Path(self.config.user_data_dir or "")
        profile.mkdir(parents=True, exist_ok=True)

        common_args = [
            *_browser_args(headless=self.config.headless),
            "--disable-http2",
        ]
        launch_kwargs: dict[str, Any] = {
            "user_data_dir": str(profile),
            "headless": self.config.headless,
            "args": common_args,
            "ignore_default_args": list(_IGNORE_DEFAULT_ARGS),
            **self._context_kwargs(merged_headers),
        }
        if self.config.proxy:
            launch_kwargs["proxy"] = {"server": self.config.proxy}
        if self.config.use_chrome_channel:
            launch_kwargs["channel"] = "chrome"

        last_error: str | None = None
        with sync_playwright() as p:
            for attempt in range(1, self.config.max_retries + 1):
                context = None
                try:
                    context = p.chromium.launch_persistent_context(**launch_kwargs)
                    page = context.pages[0] if context.pages else context.new_page()
                    page.add_init_script(
                        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
                    )
                    response = self._navigate(page, url)
                    result = self._result_from_page(
                        page=page,
                        context=context,
                        response=response,
                        strategy_name="persistent-chrome",
                        started=started,
                    )
                    context.close()
                    return result
                except Exception as exc:  # noqa: BLE001
                    last_error = f"[persistent-chrome] {exc}"
                    try:
                        if context:
                            context.close()
                    except Exception:  # noqa: BLE001
                        pass
                    # Retry without Chrome channel once if channel missing
                    if "channel" in launch_kwargs and attempt == 1:
                        launch_kwargs.pop("channel", None)
                        last_error = f"[persistent-chromium] retry after: {exc}"
                        continue
                    if attempt < self.config.max_retries:
                        time.sleep(self.config.retry_backoff * attempt)
                        continue
                    break

        return ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=round(time.perf_counter() - started, 3),
            engine=self.ENGINE,
            blocked=True,
            error=last_error or "Persistent Playwright profile failed",
        )

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ScrapeResult:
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
                engine=self.ENGINE,
                blocked=True,
                error=(
                    "playwright is not installed. Run: "
                    "pip install playwright && playwright install chromium"
                ),
            )

        merged_headers = {**self.config.extra_headers, **(headers or {})}
        started = time.perf_counter()

        if self.config.user_data_dir:
            return self._get_with_persistent_profile(
                url, merged_headers=merged_headers, started=started
            )

        last_error: str | None = None
        with sync_playwright() as p:
            strategies = self._launch_strategies(p)
            for strategy_name, browser_type, launch_kwargs in strategies:
                for attempt in range(1, self.config.max_retries + 1):
                    try:
                        browser = browser_type.launch(**launch_kwargs)
                    except Exception as exc:  # noqa: BLE001
                        last_error = f"[{strategy_name}] launch failed: {exc}"
                        break  # try next strategy

                    try:
                        context = browser.new_context(**self._context_kwargs(merged_headers))
                        page = context.new_page()
                        page.add_init_script(
                            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
                        )
                        response = self._navigate(page, url)
                        result = self._result_from_page(
                            page=page,
                            context=context,
                            response=response,
                            strategy_name=strategy_name,
                            started=started,
                        )
                        browser.close()
                        return result
                    except Exception as exc:  # noqa: BLE001
                        last_error = f"[{strategy_name}] {exc}"
                        try:
                            browser.close()
                        except Exception:  # noqa: BLE001
                            pass
                        if attempt < self.config.max_retries:
                            time.sleep(self.config.retry_backoff * attempt)
                            continue
                        break

        return ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=round(time.perf_counter() - started, 3),
            engine=self.ENGINE,
            blocked=True,
            error=last_error or "Unknown Playwright failure",
        )
