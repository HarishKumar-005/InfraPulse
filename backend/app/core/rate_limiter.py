"""Thread-safe in-memory sliding-window rate limiter for auth and invitation endpoints."""
from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request, status

from app.api.v1.error_handlers import AppError


def extract_client_ip(request: Request) -> str:
    """Resolve best-effort client IP without trusting unvalidated multi-hop spoofing."""
    if request.client is not None and request.client.host:
        return request.client.host
    real_ip = request.headers.get("X-Real-IP", "").strip()
    if real_ip:
        return real_ip
    return "unknown"


class SlidingWindowRateLimiter:
    """Bounded per-key sliding-window attempt counter using monotonic timestamps."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(
        self,
        *,
        bucket: str,
        key: str,
        max_attempts: int,
        window_seconds: int,
    ) -> None:
        """Record an attempt or raise 429 AppError with Retry-After when exceeded."""
        if max_attempts <= 0 or window_seconds <= 0:
            return

        now = time.monotonic()
        cutoff = now - float(window_seconds)
        composite_key = (bucket, key)

        with self._lock:
            entries = self._buckets[composite_key]
            while entries and entries[0] <= cutoff:
                entries.popleft()

            if len(entries) >= max_attempts:
                retry_after = max(1, math.ceil(float(window_seconds) - (now - entries[0])))
                raise AppError(
                    code="RATE_LIMIT_EXCEEDED",
                    message="Too many attempts. Please wait and try again later.",
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                )

            entries.append(now)

    def reset(self) -> None:
        """Clear all tracked rate-limit buckets."""
        with self._lock:
            self._buckets.clear()
