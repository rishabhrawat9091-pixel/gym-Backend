"""Phase 4 tests for challenges, WebSocket chat, blocks/reports, reminders, and music."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.main import create_app
from app.models.subscription import Subscription, SubscriptionPlan, SubscriptionStatus
from app.services.reminder_service import ReminderService
from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_challenges_and_opt_in_leaderboard(client: AsyncClient) -> None:
    m1 = await register_and_login(client, email="champ1@example.com", display_name="Champ One")
    m2 = await register_and_login(client, email="champ2@example.com", display_name="Champ Two")
    h1 = {"Authorization": f"Bearer {m1['access_token']}"}
    h2 = {"Authorization": f"Bearer {m2['access_token']}"}

    now = datetime.now(timezone.utc)
    c_resp = await client.post(
        "/api/v1/challenges",
        headers=h1,
        json={
            "title": "30-Day Squat Challenge",
            "metric": "workouts",
            "target_value": 15,
            "starts_at": now.isoformat(),
            "ends_at": (now + timedelta(days=30)).isoformat(),
        },
    )
    assert c_resp.status_code == 201, c_resp.text
    cid = c_resp.json()["id"]

    # m1 opts into leaderboard, m2 opts out
    j1 = await client.post(
        f"/api/v1/challenges/{cid}/join",
        headers=h1,
        json={"leaderboard_opt_in": True},
    )
    assert j1.status_code == 201
    j2 = await client.post(
        f"/api/v1/challenges/{cid}/join",
        headers=h2,
        json={"leaderboard_opt_in": False},
    )
    assert j2.status_code == 201

    await client.post(f"/api/v1/challenges/{cid}/progress", headers=h1, json={"delta": 5})
    await client.post(f"/api/v1/challenges/{cid}/progress", headers=h2, json={"delta": 10})

    lb = await client.get(f"/api/v1/challenges/{cid}/leaderboard", headers=h1)
    assert lb.status_code == 200
    lb_data = lb.json()
    assert lb_data["total"] == 1
    assert lb_data["items"][0]["display_name"] == "Champ One"


@pytest.mark.asyncio
async def test_chat_websocket_block_and_report(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    u1 = await register_and_login(client, email="chat1@example.com")
    u2 = await register_and_login(client, email="chat2@example.com")
    h2 = {"Authorization": f"Bearer {u2['access_token']}"}

    app = create_app()

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as sync_client:
        with sync_client.websocket_connect(f"/api/v1/chat/ws?token={u1['access_token']}") as ws1:
            ws1.send_json({"recipient_id": u2["user"]["id"], "content": "Hey, ready for leg day?"})
            echoed = ws1.receive_json()
            assert echoed["content"] == "Hey, ready for leg day?"

    # History visible to both
    hist = await client.get(f"/api/v1/chat/messages/{u1['user']['id']}", headers=h2)
    assert hist.status_code == 200
    assert hist.json()["total"] == 1
    msg_id = hist.json()["items"][0]["id"]

    # u2 blocks u1 -> WebSocket send returns error
    blk = await client.post(f"/api/v1/chat/blocks/{u1['user']['id']}", headers=h2)
    assert blk.status_code == 200

    with TestClient(app) as sync_client:
        with sync_client.websocket_connect(f"/api/v1/chat/ws?token={u1['access_token']}") as ws1:
            ws1.send_json({"recipient_id": u2["user"]["id"], "content": "Blocked msg"})
            err = ws1.receive_json()
            assert "blocked" in err["error"].lower()

    # Report message
    rep = await client.post(
        "/api/v1/chat/reports",
        headers=h2,
        json={
            "reported_user_id": u1["user"]["id"],
            "message_id": msg_id,
            "category": "abuse",
            "reason": "Unwanted messages",
        },
    )
    assert rep.status_code == 201

    # Unblock
    unblk = await client.delete(f"/api/v1/chat/blocks/{u1['user']['id']}", headers=h2)
    assert unblk.status_code == 200


@pytest.mark.asyncio
async def test_reminders_and_music_playlists(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    m1 = await register_and_login(client, email="rem1@example.com")
    m2 = await register_and_login(client, email="rem2@example.com")
    h1 = {"Authorization": f"Bearer {m1['access_token']}"}
    h2 = {"Authorization": f"Bearer {m2['access_token']}"}

    # Create workout reminder
    sched = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    rem = await client.post(
        "/api/v1/reminders",
        headers=h1,
        json={
            "title": "Leg Day",
            "body": "Time for squats at 6pm",
            "scheduled_for": sched,
            "channel": "in_app",
        },
    )
    assert rem.status_code == 201
    rem_id = rem.json()["id"]

    # Mark read
    read = await client.patch(f"/api/v1/reminders/{rem_id}/read", headers=h1)
    assert read.status_code == 200
    assert read.json()["read_at"] is not None

    # Expiring subscription reminder generation
    plan = SubscriptionPlan(name="Quick Plan", duration_days=30, price_cents=1000)
    db_session.add(plan)
    await db_session.flush()
    now = datetime.now(timezone.utc)
    sub = Subscription(
        member_id=m1["user"]["id"] if isinstance(m1["user"]["id"], str) else m1["user"]["id"],
        plan_id=plan.id,
        status=SubscriptionStatus.ACTIVE,
        starts_at=now - timedelta(days=28),
        ends_at=now + timedelta(days=2),
    )
    # Use UUID object for member_id
    import uuid
    sub.member_id = uuid.UUID(m1["user"]["id"])
    db_session.add(sub)
    await db_session.commit()

    created_count = await ReminderService(db_session).generate_expiry_reminders(days_ahead=3)
    assert created_count == 1

    # Music playlists
    pl = await client.post(
        "/api/v1/music/playlists",
        headers=h1,
        json={
            "title": "Heavy PR Mix",
            "platform": "spotify",
            "url": "https://open.spotify.com/playlist/12345",
            "mood_tag": "intense",
            "is_public": True,
        },
    )
    assert pl.status_code == 201
    pl_id = pl.json()["id"]

    # Another member cannot delete m1's playlist
    forbidden_del = await client.delete(f"/api/v1/music/playlists/{pl_id}", headers=h2)
    assert forbidden_del.status_code == 403

    ok_del = await client.delete(f"/api/v1/music/playlists/{pl_id}", headers=h1)
    assert ok_del.status_code == 200
