"""Async Redis caching utility with graceful fallback when Redis is unavailable."""

import json
from typing import Any, Optional

import redis.asyncio as aioredis

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RedisCache:
    """Thin async JSON cache backed by Redis."""

    def __init__(self) -> None:
        self._client: Optional[aioredis.Redis] = None
        self._warned = False

    async def connect(self, redis_url: Optional[str] = None) -> None:
        """Initialize the Redis client if REDIS_URL is configured."""
        url = (redis_url if redis_url is not None else get_settings().REDIS_URL).strip()
        if not url:
            self._client = None
            return
        try:
            client = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=2)
            await client.ping()
            self._client = client
            self._warned = False
            logger.info("Redis cache connected")
        except Exception as exc:
            self._client = None
            if not self._warned:
                logger.warning(
                    "Redis unavailable; running without cache",
                    extra={"extra_data": {"error": type(exc).__name__}},
                )
                self._warned = True

    async def close(self) -> None:
        """Close the underlying Redis connection cleanly."""
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass
            self._client = None

    async def ping(self) -> bool:
        """Return True when Redis responds to PING."""
        if self._client is None:
            return False
        try:
            return bool(await self._client.ping())
        except Exception:
            return False

    async def get_json(self, key: str) -> Optional[Any]:
        """Fetch and decode a JSON value from cache, or None on miss/error."""
        if self._client is None:
            return None
        try:
            raw = await self._client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.warning(
                "Redis GET failed",
                extra={"extra_data": {"key": key, "error": type(exc).__name__}},
            )
            return None

    async def set_json(
        self, key: str, value: Any, ttl_seconds: Optional[int] = None
    ) -> None:
        """JSON-encode and store a value with TTL."""
        if self._client is None:
            return
        ttl = ttl_seconds if ttl_seconds is not None else get_settings().CACHE_TTL_SECONDS
        try:
            payload = json.dumps(value, default=str)
            await self._client.set(key, payload, ex=ttl)
        except Exception as exc:
            logger.warning(
                "Redis SET failed",
                extra={"extra_data": {"key": key, "error": type(exc).__name__}},
            )

    async def delete(self, key: str) -> None:
        """Delete a single cache key."""
        if self._client is None:
            return
        try:
            await self._client.delete(key)
        except Exception:
            pass

    async def delete_prefix(self, prefix: str) -> None:
        """Delete all keys matching a prefix using SCAN."""
        if self._client is None:
            return
        try:
            keys = [k async for k in self._client.scan_iter(match=f"{prefix}*")]
            if keys:
                await self._client.delete(*keys)
        except Exception:
            pass


cache = RedisCache()
