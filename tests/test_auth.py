"""Phase 1 tests for health check and authentication lifecycle."""

import pytest
from httpx import AsyncClient

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["cache"] in ("ok", "unavailable")


@pytest.mark.asyncio
async def test_register_login_refresh_logout(client: AsyncClient) -> None:
    reg = await register_and_login(client, email="alex@example.com")
    assert reg["access_token"]
    assert reg["refresh_token"]
    assert reg["user"]["email"] == "alex@example.com"
    assert reg["user"]["role"] == "member"

    # Duplicate registration fails with 409
    dup = await client.post(
        "/api/v1/auth/register",
        json={"email": "alex@example.com", "password": "StrongPass123!"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"

    # Wrong password fails with 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alex@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alex@example.com", "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    tokens = login.json()

    # Refresh rotates token
    refreshed = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # Reusing old refresh token is rejected
    reused = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reused.status_code == 401

    # Logout revokes the current refresh token
    logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_tokens["refresh_token"]},
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert logout.status_code == 200

    after_logout = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert after_logout.status_code == 401
