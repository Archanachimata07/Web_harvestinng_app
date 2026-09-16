"""Fallback runner: try engines in order until one succeeds."""

from __future__ import annotations

from typing import Any, Callable

from shared.result import ScrapeResult


DEFAULT_ORDER = ("cloudscraper", "playwright", "flaresolverr")


def scrape_with_fallback(
    url: str,
    engine_builders: dict[str, Callable[[], Any]],
    *,
    order: tuple[str, ...] = DEFAULT_ORDER,
) -> tuple[ScrapeResult, list[dict[str, Any]]]:
    """
    Try each engine until a non-blocked result with HTML is returned.
    Returns (best_result, attempts_log).
    """
    attempts: list[dict[str, Any]] = []
    last: ScrapeResult | None = None

    for name in order:
        builder = engine_builders.get(name)
        if builder is None:
            attempts.append({"engine": name, "skipped": True, "reason": "not configured"})
            continue
        try:
            engine = builder()
            result = engine.get(url)
        except Exception as exc:  # noqa: BLE001
            attempts.append({"engine": name, "error": str(exc), "blocked": True})
            continue

        last = result
        attempts.append(
            {
                "engine": name,
                "status_code": result.status_code,
                "blocked": result.blocked,
                "elapsed_seconds": result.elapsed_seconds,
                "error": result.error,
                "html_length": len(result.html or ""),
            }
        )
        if not result.blocked and result.status_code and result.html:
            result.engine = f"auto:{name}"
            return result, attempts

    if last is None:
        last = ScrapeResult(
            url=url,
            status_code=0,
            html="",
            headers={},
            cookies={},
            elapsed_seconds=0.0,
            engine="auto",
            blocked=True,
            error="All engines failed or were unavailable",
        )
    else:
        last.engine = f"auto:{last.engine}"
    return last, attempts
