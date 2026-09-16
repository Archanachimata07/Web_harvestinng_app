"""Simple rate limiter for polite scraping."""

from __future__ import annotations

import random
import threading
import time
from collections import deque


class RateLimiter:
    """Enforce max requests per minute plus optional random jitter delays.

    Thread-safe: a single instance can be shared across parallel workers so
    the request rate is capped globally, not per-worker.
    """

    def __init__(
        self,
        *,
        requests_per_minute: float = 0,
        min_delay: float = 0.0,
        max_delay: float = 0.0,
    ) -> None:
        self.requests_per_minute = max(0.0, requests_per_minute)
        self.min_delay = max(0.0, min_delay)
        self.max_delay = max(self.min_delay, max_delay)
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        # Only the timestamp bookkeeping is done under the lock; the actual
        # sleeps happen outside it so parallel workers don't serialize on
        # each other's politeness delay.
        sleep_for = 0.0
        with self._lock:
            now = time.monotonic()
            if self.requests_per_minute > 0:
                window = 60.0
                while self._timestamps and now - self._timestamps[0] > window:
                    self._timestamps.popleft()
                if len(self._timestamps) >= self.requests_per_minute:
                    sleep_for = max(0.0, window - (now - self._timestamps[0]) + 0.05)
            self._timestamps.append(time.monotonic())

        if sleep_for > 0:
            time.sleep(sleep_for)

        if self.max_delay > 0:
            time.sleep(random.uniform(self.min_delay, self.max_delay))
