"""Rate limiter + fallback plumbing smoke (no network)."""

from __future__ import annotations

from shared.fallback import scrape_with_fallback
from shared.rate_limit import RateLimiter
from shared.result import ScrapeResult


class _OkEngine:
    ENGINE = "ok"

    def get(self, url: str):
        return ScrapeResult(
            url=url,
            status_code=200,
            html="<html><title>OK</title><h1>Hi</h1></html>",
            headers={},
            cookies={},
            elapsed_seconds=0.01,
            engine=self.ENGINE,
            blocked=False,
        )


class _BlockedEngine:
    ENGINE = "blocked"

    def get(self, url: str):
        return ScrapeResult(
            url=url,
            status_code=403,
            html="<html><title>Just a moment...</title><div id='challenge-platform'></div></html>",
            headers={},
            cookies={},
            elapsed_seconds=0.01,
            engine=self.ENGINE,
            blocked=True,
            error="blocked",
        )


def test_rate_limiter_zero_rpm_no_crash():
    limiter = RateLimiter(requests_per_minute=0, min_delay=0, max_delay=0)
    limiter.wait()


def test_fallback_uses_second_engine():
    builders = {
        "blocked": lambda: _BlockedEngine(),
        "ok": lambda: _OkEngine(),
    }
    result, attempts = scrape_with_fallback(
        "https://example.com",
        builders,
        order=("blocked", "ok"),
    )
    assert result.blocked is False
    assert "ok" in result.engine
    assert len(attempts) >= 1
