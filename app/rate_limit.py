"""In-memory per-user sliding-window rate limiter for expensive endpoints.

Limitation: state lives in process memory only. Limits reset on server restart and
are not shared across multiple worker processes. Shared multi-worker limits would
require an external store such as Redis or Postgres.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from app.errors import ServiceError

RATE_LIMIT_MESSAGE = "Too many requests, try again shortly"


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window limiter keyed by authenticated user_id."""

    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if limit < 1:
            raise ValueError("rate limit must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def _prune_key(self, key: str, cutoff: float) -> deque[float] | None:
        bucket = self._buckets.get(key)
        if bucket is None:
            return None
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            del self._buckets[key]
            return None
        return bucket

    def _sweep_expired(self, cutoff: float) -> None:
        expired_keys = [
            k for k, bucket in self._buckets.items() if not bucket or bucket[-1] <= cutoff
        ]
        for k in expired_keys:
            del self._buckets[k]

    def check(self, key: str) -> tuple[bool, int]:
        """Record one request for ``key`` if allowed.

        Returns ``(allowed, retry_after_seconds)``. ``retry_after_seconds`` is 0
        when allowed, and at least 1 when rate limited.
        """
        with self._lock:
            now = self._clock()
            cutoff = now - self.window_seconds
            if len(self._buckets) > 1000:
                self._sweep_expired(cutoff)
            bucket = self._prune_key(key, cutoff)
            if bucket is not None and len(bucket) >= self.limit:
                retry_after = max(1, math.ceil((bucket[0] + self.window_seconds) - now))
                return False, retry_after
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket
            bucket.append(now)
            return True, 0


def rate_limit_error(retry_after_seconds: int) -> ServiceError:
    return ServiceError(
        "rate_limited",
        RATE_LIMIT_MESSAGE,
        retry_after_seconds=max(1, int(retry_after_seconds)),
    )


def rate_limit_tool_error(retry_after_seconds: int) -> dict[str, object]:
    return {
        "ok": False,
        "error": {
            "code": "rate_limited",
            "message": RATE_LIMIT_MESSAGE,
            "details": {"retry_after_seconds": max(1, int(retry_after_seconds))},
        },
    }
