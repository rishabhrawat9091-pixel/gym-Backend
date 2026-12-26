"""Phase 5 tests for Admin / Boss Bot endpoints, permissions, and seed data."""

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.seed import seed_database
from app.models.trainer import Trainer
from app.models.user import User, UserRole
from app.services.llm import get_llm_provider
from tests.conftest import create_admin_headers, register_and_login
from tests.test_trainers_ai import FakeLLMProvider


@pytest.mark.asyncio
async def test_admin_boss_bot_endpoints_and_permissions(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    member = await register_and_login(
        client, email="regular@example.com", display_name="Hidden Member Name"
    )
    member_headers = {"Authorization": f"Bearer {member['access_token']}"}
    admin_headers = await create_admin_headers(db_session)

    # Regular member cannot access any /admin endpoint
    for path in (
        "/api/v1/admin/dashboard/attendance",
        "/api/v1/admin/dashboard/inactive-members",
        "/api/v1/admin/dashboard/expiring-subscriptions",
        "/api/v1/admin/dashboard/trainer-load",
        "/api/v1/admin/dashboard/safety-cases",
    ):
        resp = await client.get(path, headers=member_headers)
        assert resp.status_code == 403

    fake_llm = FakeLLMProvider()
    app = client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_llm_provider] = lambda: fake_llm

    try:
        forbidden_summary = await client.post(
            "/api/v1/admin/boss-bot/summary", headers=member_headers
        )
        assert forbidden_summary.status_code == 403

        # Admin can access all dashboards
        att = await client.get("/api/v1/admin/dashboard/attendance", headers=admin_headers)
        assert att.status_code == 200
        assert att.json()["active_members"] >= 1

        inactive = await client.get(
            "/api/v1/admin/dashboard/inactive-members", headers=admin_headers
        )
        assert inactive.status_code == 200
        assert len(inactive.json()) >= 1

        exp = await client.get(
            "/api/v1/admin/dashboard/expiring-subscriptions", headers=admin_headers
        )
        assert exp.status_code == 200

        loads = await client.get("/api/v1/admin/dashboard/trainer-load", headers=admin_headers)
        assert loads.status_code == 200
        assert len(loads.json()) == 3

        safety = await client.get("/api/v1/admin/dashboard/safety-cases", headers=admin_headers)
        assert safety.status_code == 200
        assert "flagged_ai_chats" in safety.json()

        # Boss Bot daily summary uses mocked LLM and sends NO PII
        summary = await client.post("/api/v1/admin/boss-bot/summary", headers=admin_headers)
        assert summary.status_code == 200, summary.text
        assert "Daily gym summary" in summary.json()["summary"]

        sent_to_llm = json.dumps(fake_llm.captured_messages)
        assert "Hidden Member Name" not in sent_to_llm
        assert "regular@example.com" not in sent_to_llm
    finally:
        app.dependency_overrides.pop(get_llm_provider, None)


@pytest.mark.asyncio
async def test_seed_database_idempotent(db_session: AsyncSession) -> None:
    await seed_database(db_session)
    # Run twice to verify idempotency
    await seed_database(db_session)

    admins = int(
        (
            await db_session.execute(
                select(func.count(User.id)).where(User.role == UserRole.ADMIN)
            )
        ).scalar_one()
    )
    members = int(
        (
            await db_session.execute(
                select(func.count(User.id)).where(User.role == UserRole.MEMBER)
            )
        ).scalar_one()
    )
    trainers = int(
        (await db_session.execute(select(func.count(Trainer.id)))).scalar_one()
    )

    assert admins == 1
    assert trainers == 3
    assert members == 9
