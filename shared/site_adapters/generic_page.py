"""Universal page-harvest adapter — applies to any http(s) URL."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from shared.site_adapters.types import AdapterField, AdapterOutcome


class GenericPageAdapter:
    """
    Always-available adapter for arbitrary websites.

    Does not replace the normal scrape engine by itself — its fields are applied
    during Playwright page harvest (wait / click / scroll / settle).
    """

    id = "generic_page"
    name = "Universal page harvest"
    description = (
        "Works for any website. Optional controls: wait for a CSS element, click before "
        "capture, scroll for lazy-loaded content, and extra settle time. "
        "Leave fields blank for a normal page fetch."
    )
    example_url = "https://example.com/"

    def matches(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except Exception:  # noqa: BLE001
            return False
        return (parsed.scheme or "").lower() in ("http", "https") and bool(parsed.netloc)

    def normalize_url(self, url: str) -> str:
        return url

    def fields(self) -> list[AdapterField]:
        return [
            AdapterField(
                key="generic_wait_selector",
                label="Wait for CSS selector (optional)",
                placeholder="main, article, .results-list",
                help_text="Playwright waits until this element appears before capturing HTML.",
            ),
            AdapterField(
                key="generic_click_selector",
                label="Click CSS selector first (optional)",
                placeholder="button.accept-cookies, .load-more",
                help_text="Click this element once after load (cookie banner, Load more, …).",
            ),
            AdapterField(
                key="generic_scroll_rounds",
                label="Scroll rounds (optional)",
                placeholder="0",
                help_text="How many times to scroll to the bottom for lazy-loaded lists (0–20).",
            ),
            AdapterField(
                key="generic_settle_ms",
                label="Extra settle ms (optional)",
                placeholder="5000",
                help_text="Extra wait after load before capture (milliseconds).",
            ),
            AdapterField(
                key="generic_force_playwright",
                label="Force Playwright (yes/no)",
                placeholder="yes",
                help_text="Set to yes to render JS even when Engine is auto/cloudscraper.",
            ),
        ]

    def is_ready(self, params: dict[str, Any]) -> bool:
        # Always ready — all fields optional; blank = plain page harvest.
        return True

    def run(self, url: str, params: dict[str, Any], *, args: Any) -> AdapterOutcome:
        """
        Not used as a standalone adapter run — generic params are applied in scrape_one.
        Kept for Protocol compatibility.
        """
        from shared.result import ScrapeResult

        empty = ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=0.0,
            engine="adapter:generic_page",
            blocked=False,
            error="generic_page applies options during normal scrape; do not call run()",
        )
        return AdapterOutcome(result=empty, message=empty.error)
