"""Phase 1 tests for member profiles, consents, export, and deletion."""

import pytest
from httpx import AsyncClient

from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_profile_update_and_timezone_validation(client: AsyncClient) -> None:
    auth = await register_and_login(client, email="sam@example.com")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    # Unauthenticated request rejected
    unauth = await client.get("/api/v1/members/me/profile")
    assert unauth.status_code == 401

    # Update profile
    upd = await client.put(
        "/api/v1/members/me/profile",
        headers=headers,
        json={
            "display_name": "Sam",
            "age": 27,
            "height_cm": 175.0,
            "weight_kg": 72.5,
            "goal": "Build lean muscle",
            "diet_preference": "high-protein",
            "injuries": ["left knee"],
            "conditions": [],
            "timezone": "America/New_York",
            "planned_days": [0, 2, 4],
        },
    )
    assert upd.status_code == 200, upd.text
    data = upd.json()
    assert data["display_name"] == "Sam"
    assert data["timezone"] == "America/New_York"
    assert data["injuries"] == ["left knee"]

    # Invalid timezone rejected
    bad_tz = await client.put(
        "/api/v1/members/me/profile",
        headers=headers,
        json={"timezone": "Mars/Olympus"},
    )
    assert bad_tz.status_code == 422


@pytest.mark.asyncio
async def test_consents_export_and_delete(client: AsyncClient) -> None:
    auth = await register_and_login(client, email="minor@example.com")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    # Guardian consent requires guardian_name & guardian_contact when granted=true
    bad_guardian = await client.post(
        "/api/v1/members/me/consents",
        headers=headers,
        json={"consent_type": "guardian", "granted": True},
    )
    assert bad_guardian.status_code == 422

    ok_guardian = await client.post(
        "/api/v1/members/me/consents",
        headers=headers,
        json={
            "consent_type": "guardian",
            "granted": True,
            "guardian_name": "Parent Name",
            "guardian_contact": "parent@example.com",
        },
    )
    assert ok_guardian.status_code == 200
    assert ok_guardian.json()["granted"] is True

    ok_ai = await client.post(
        "/api/v1/members/me/consents",
        headers=headers,
        json={"consent_type": "ai_health_data", "granted": True},
    )
    assert ok_ai.status_code == 200

    # Export data
    export = await client.get("/api/v1/members/me/export", headers=headers)
    assert export.status_code == 200
    exp_json = export.json()
    assert exp_json["user"]["email"] == "minor@example.com"
    assert len(exp_json["consents"]) == 2

    # Delete account
    deleted = await client.delete("/api/v1/members/me", headers=headers)
    assert deleted.status_code == 200

    # Subsequent access with same token is rejected
    after_del = await client.get("/api/v1/members/me/profile", headers=headers)
    assert after_del.status_code == 401
