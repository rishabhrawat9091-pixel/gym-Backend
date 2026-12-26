"""Phase 2 tests for subscription plans, renewals, and manual payment approvals."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import create_admin_headers, register_and_login


@pytest.mark.asyncio
async def test_subscription_plan_and_manual_payment_flow(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    member = await register_and_login(client, email="submember@example.com")
    member_headers = {"Authorization": f"Bearer {member['access_token']}"}
    admin_headers = await create_admin_headers(db_session)

    # Member cannot create plan
    forbidden_plan = await client.post(
        "/api/v1/subscriptions/plans",
        headers=member_headers,
        json={"name": "Monthly Pro", "duration_days": 30, "price_cents": 4999},
    )
    assert forbidden_plan.status_code == 403

    # Admin creates plan
    plan_resp = await client.post(
        "/api/v1/subscriptions/plans",
        headers=admin_headers,
        json={
            "name": "Monthly Pro",
            "duration_days": 30,
            "price_cents": 4999,
            "currency": "USD",
            "features": ["AI Trainer", "Gym Access"],
        },
    )
    assert plan_resp.status_code == 201, plan_resp.text
    plan_id = plan_resp.json()["id"]

    # List plans
    plans_list = await client.get("/api/v1/subscriptions/plans")
    assert plans_list.status_code == 200
    assert plans_list.json()["total"] == 1

    # Member requests renewal
    renew = await client.post(
        "/api/v1/subscriptions/renew",
        headers=member_headers,
        json={"plan_id": plan_id, "method": "manual_cash", "reference": "CASH-001"},
    )
    assert renew.status_code == 201, renew.text
    renew_data = renew.json()
    assert renew_data["subscription"]["status"] == "pending"
    assert renew_data["payment"]["status"] == "pending"
    payment_id = renew_data["payment"]["id"]

    # Member cannot approve own payment
    member_approve = await client.post(
        f"/api/v1/subscriptions/payments/{payment_id}/approve",
        headers=member_headers,
        json={"approved": True},
    )
    assert member_approve.status_code == 403

    # Admin approves payment -> subscription becomes active
    admin_approve = await client.post(
        f"/api/v1/subscriptions/payments/{payment_id}/approve",
        headers=admin_headers,
        json={"approved": True},
    )
    assert admin_approve.status_code == 200, admin_approve.text
    approved_data = admin_approve.json()
    assert approved_data["payment"]["status"] == "approved"
    assert approved_data["subscription"]["status"] == "active"
    assert approved_data["subscription"]["ends_at"] is not None

    # Member checks subscription status
    my_sub = await client.get("/api/v1/subscriptions/me", headers=member_headers)
    assert my_sub.status_code == 200
    assert my_sub.json()["status"] == "active"
