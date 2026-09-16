"""
Engine 3: FlareSolverr

Talks to a local FlareSolverr HTTP service (usually Docker). FlareSolverr
opens a real browser, solves Cloudflare, and returns HTML + cookies.
Your Python code stays lightweight; the heavy browser runs in the service.

Start the service first:
  docker compose up -d
Default API: http://localhost:8191/v1
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from shared.result import ScrapeResult, looks_blocked


@dataclass
class FlareSolverrConfig:
    api_url: str = "http://localhost:8191/v1"
    max_timeout_ms: int = 60_000
    proxy: str | None = None
    max_retries: int = 2
    retry_backoff: float = 2.0


class FlareSolverrEngine:
    ENGINE = "flaresolverr"

    def __init__(self, config: FlareSolverrConfig | None = None) -> None:
        self.config = config or FlareSolverrConfig()

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ScrapeResult:
        # headers are largely ignored by FlareSolverr request.get; kept for API symmetry
        _ = headers
        last_error: str | None = None

        for attempt in range(1, self.config.max_retries + 1):
            started = time.perf_counter()
            payload: dict = {
                "cmd": "request.get",
                "url": url,
                "maxTimeout": self.config.max_timeout_ms,
            }
            if self.config.proxy:
                payload["proxy"] = {"url": self.config.proxy}

            try:
                response = requests.post(
                    self.config.api_url,
                    json=payload,
                    timeout=(self.config.max_timeout_ms / 1000) + 15,
                )
                elapsed = time.perf_counter() - started
                data = response.json()

                if data.get("status") != "ok":
                    last_error = data.get("message") or str(data)
                    if attempt < self.config.max_retries:
                        time.sleep(self.config.retry_backoff * attempt)
                        continue
                    return ScrapeResult(
                        url=url,
                        status_code=0,
                        html="",
                        headers={},
                        cookies={},
                        elapsed_seconds=round(elapsed, 3),
                        engine=self.ENGINE,
                        blocked=True,
                        error=last_error,
                    )

                solution = data.get("solution") or {}
                html = solution.get("response") or ""
                status = int(solution.get("status") or 0)
                final_url = solution.get("url") or url
                cookies_list = solution.get("cookies") or []
                cookies = {
                    c.get("name"): c.get("value")
                    for c in cookies_list
                    if c.get("name")
                }
                resp_headers = solution.get("headers") or {}
                blocked = looks_blocked(status, html)

                return ScrapeResult(
                    url=final_url,
                    status_code=status,
                    html=html,
                    headers=dict(resp_headers),
                    cookies=cookies,
                    elapsed_seconds=round(elapsed, 3),
                    engine=self.ENGINE,
                    blocked=blocked,
                    error="Cloudflare challenge/block detected" if blocked else None,
                )
            except requests.exceptions.ConnectionError:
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
                        f"Cannot reach FlareSolverr at {self.config.api_url}. "
                        "Start it with: docker compose up -d"
                    ),
                )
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
            error=last_error or "Unknown FlareSolverr failure",
        )
