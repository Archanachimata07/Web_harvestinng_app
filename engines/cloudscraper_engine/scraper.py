"""
Engine 1: cloudscraper

Lightweight HTTP client that spoofs browsers and solves older Cloudflare
JS challenges. Fast, no browser install — often fails on modern Turnstile
/ Bot Manager sites (e.g. DoorDash).
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any

import cloudscraper
import requests

from shared.result import ScrapeResult, looks_blocked


@dataclass
class CloudscraperConfig:
    browser: str = "chrome"
    platform: str = "windows"
    desktop: bool = True
    mobile: bool = False
    delay: float = 5.0
    interpreter: str | None = None
    timeout: int = 30
    max_retries: int = 3
    retry_backoff: float = 2.0
    min_request_delay: float = 1.0
    max_request_delay: float = 3.0
    proxy: str | None = None
    captcha_provider: str | None = None
    captcha_api_key: str | None = None
    debug: bool = False
    extra_headers: dict[str, str] = field(default_factory=dict)


class CloudscraperEngine:
    ENGINE = "cloudscraper"

    def __init__(self, config: CloudscraperConfig | None = None) -> None:
        self.config = config or CloudscraperConfig()
        self._session = requests.Session()
        self._scraper = self._build_scraper()

    def _build_scraper(self) -> cloudscraper.CloudScraper:
        kwargs: dict[str, Any] = {
            "browser": {
                "browser": self.config.browser,
                "platform": self.config.platform,
                "desktop": self.config.desktop,
                "mobile": self.config.mobile,
            },
            "delay": self.config.delay,
            "debug": self.config.debug,
            "sess": self._session,
        }
        if self.config.interpreter:
            kwargs["interpreter"] = self.config.interpreter
        if self.config.captcha_provider and self.config.captcha_api_key:
            kwargs["captcha"] = {
                "provider": self.config.captcha_provider,
                "api_key": self.config.captcha_api_key,
            }
        return cloudscraper.create_scraper(**kwargs)

    @property
    def proxies(self) -> dict[str, str] | None:
        if not self.config.proxy:
            return None
        return {"http": self.config.proxy, "https": self.config.proxy}

    def _human_delay(self) -> None:
        lo = self.config.min_request_delay
        hi = self.config.max_request_delay
        if hi > 0:
            time.sleep(random.uniform(lo, max(lo, hi)))

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ScrapeResult:
        merged = {**self.config.extra_headers, **(headers or {})}
        last_error: str | None = None

        for attempt in range(1, self.config.max_retries + 1):
            self._human_delay()
            started = time.perf_counter()
            try:
                response = self._scraper.get(
                    url,
                    headers=merged or None,
                    proxies=self.proxies,
                    timeout=self.config.timeout,
                )
                elapsed = time.perf_counter() - started
                html = response.text or ""
                blocked = looks_blocked(response.status_code, html)
                result = ScrapeResult(
                    url=str(response.url),
                    status_code=response.status_code,
                    html=html,
                    headers=dict(response.headers),
                    cookies={c.name: c.value for c in response.cookies},
                    elapsed_seconds=round(elapsed, 3),
                    engine=self.ENGINE,
                    blocked=blocked,
                    error="Cloudflare challenge/block detected" if blocked else None,
                )
                if blocked and attempt < self.config.max_retries:
                    time.sleep(self.config.retry_backoff * attempt)
                    continue
                return result
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                if attempt < self.config.max_retries:
                    time.sleep(self.config.retry_backoff * attempt)
                    continue
                return ScrapeResult(
                    url=url,
                    status_code=0,
                    html="",
                    headers={},
                    cookies={},
                    elapsed_seconds=0.0,
                    engine=self.ENGINE,
                    blocked=True,
                    error=last_error,
                )

        return ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=0.0,
            engine=self.ENGINE,
            blocked=True,
            error=last_error or "Unknown scrape failure",
        )
