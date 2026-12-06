"""In-process sliding-window rate limiter for public endpoints (login).

For multi-instance deployments replace with a shared store (e.g. Redis); the interface is
intentionally small.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    def __init__(self, max_attempts: int, window_seconds: float) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allowed(self, key: str, now: float | None = None) -> bool:
        """True if the key is below the limit (does not record an attempt)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits.get(key)
            if not bucket:
                return True
            while bucket and now - bucket[0] > self.window_seconds:
                bucket.popleft()
            return len(bucket) < self.max_attempts

    def record(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._hits.setdefault(key, deque()).append(now)
            if len(self._hits) > 10_000:  # bound memory under attack
                self._prune(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)

    def _prune(self, now: float) -> None:
        for k in [k for k, b in self._hits.items() if not b or now - b[-1] > self.window_seconds]:
            del self._hits[k]
