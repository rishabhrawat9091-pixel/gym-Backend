"""In-memory sliding-window rate limiter."""

import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import RateLimitError


class SlidingWindowRateLimiter:
    """Simple per-key sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        """Raise RateLimitError if key exceeds limit within window_seconds."""
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise RateLimitError("Too many requests. Please slow down.")
        bucket.append(now)

    def reset(self) -> None:
        """Clear all rate-limit buckets (useful in tests)."""
        self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


async def rate_limit_dependency(request: Request) -> None:
    """FastAPI dependency applying per-client IP rate limiting."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    key = f"{client_ip}:{request.url.path}"
    rate_limiter.check(key, limit=settings.RATE_LIMIT_PER_MINUTE, window_seconds=60)
