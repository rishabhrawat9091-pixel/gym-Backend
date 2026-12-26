"""Tests for RedisCache behavior and cache invalidation."""

from typing import AsyncIterator, Dict, Optional

import pytest
from httpx import AsyncClient

from app.core.cache import cache
from tests.conftest import register_and_login


class FakeAsyncRedis:
    """Minimal in-memory async Redis stub for unit/integration testing."""

    def __init__(self) -> None:
        self.store: Dict[str, str] = {}

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> Optional[str]:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: Optional[int] = None) -> None:
        self.store[key] = value

    async def delete(self, *keys: str) -> None:
        for k in keys:
            self.store.pop(k, None)

    async def scan_iter(self, match: str = "*") -> AsyncIterator[str]:
        prefix = match.rstrip("*")
        for k in list(self.store.keys()):
            if k.startswith(prefix):
                yield k

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_redis_cache_set_get_and_prefix_delete() -> None:
    fake = FakeAsyncRedis()
    cache._client = fake  # type: ignore[assignment]
    try:
        assert await cache.ping() is True
        await cache.set_json("demo:1", {"ok": True}, ttl_seconds=60)
        await cache.set_json("demo:2", {"count": 2}, ttl_seconds=60)
        assert await cache.get_json("demo:1") == {"ok": True}

        await cache.delete_prefix("demo:")
        assert await cache.get_json("demo:1") is None
        assert await cache.get_json("demo:2") is None
    finally:
        cache._client = None


@pytest.mark.asyncio
async def test_trainers_and_exercises_use_cache(client: AsyncClient) -> None:
    fake = FakeAsyncRedis()
    cache._client = fake  # type: ignore[assignment]
    try:
        # First call populates trainers cache
        resp1 = await client.get("/api/v1/trainers")
        assert resp1.status_code == 200
        assert "trainers:list" in fake.store

        # Second call served from cache
        resp2 = await client.get("/api/v1/trainers")
        assert resp2.status_code == 200
        assert resp2.json() == resp1.json()

        # Exercises cache populated on GET and invalidated on POST
        member = await register_and_login(client, email="cacheuser@example.com")
        headers = {"Authorization": f"Bearer {member['access_token']}"}
        ex_list = await client.get("/api/v1/workouts/exercises", headers=headers)
        assert ex_list.status_code == 200
        assert any(k.startswith("exercises:list:") for k in fake.store)

        await client.post(
            "/api/v1/workouts/exercises",
            headers=headers,
            json={
                "name": "Cable Fly",
                "category": "Chest",
                "muscle_group": "Chest",
            },
        )
        assert not any(k.startswith("exercises:list:") for k in fake.store)
    finally:
        cache._client = None
