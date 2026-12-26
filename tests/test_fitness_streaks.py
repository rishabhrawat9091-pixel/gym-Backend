"""Phase 2 tests for workout logs, attendance, progress, and timezone-aware streaks."""

from datetime import date

import pytest
from httpx import AsyncClient

from app.services.fitness_service import compute_streaks
from tests.conftest import register_and_login


def test_compute_streaks_rest_days_do_not_break() -> None:
    # Planned: Mon (0), Wed (2), Fri (4)
    # 2026-12-21 is Monday, 2026-12-23 is Wednesday, 2026-12-25 is Friday
    planned = [0, 2, 4]
    completed = {date(2026, 12, 21), date(2026, 12, 23)}
    # Evaluate on Thursday 2026-12-24 (Tue 22 & Thu 24 are rest days)
    current, longest, last_done = compute_streaks(
        completed_dates=completed,
        planned_days=planned,
        today_local=date(2026, 12, 24),
    )
    assert current == 2
    assert longest == 2
    assert last_done == date(2026, 12, 23)


def test_compute_streaks_missed_planned_day_breaks_current() -> None:
    # Planned: Mon (0), Wed (2), Fri (4)
    # Completed Mon Dec 14 and Wed Dec 16, missed Fri Dec 18, completed Mon Dec 21
    planned = [0, 2, 4]
    completed = {date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 21)}
    current, longest, _ = compute_streaks(
        completed_dates=completed,
        planned_days=planned,
        today_local=date(2026, 12, 21),
    )
    assert current == 1
    assert longest == 2


@pytest.mark.asyncio
async def test_workouts_attendance_and_streaks_api(client: AsyncClient) -> None:
    auth = await register_and_login(
        client, email="lifter@example.com", timezone="America/New_York"
    )
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    # Log a workout
    log_resp = await client.post(
        "/api/v1/workouts/logs",
        headers=headers,
        json={
            "exercises": [{"name": "Squat", "sets": 4, "reps": 6, "weight_kg": 100.0}],
            "duration_min": 45,
            "notes": "Felt strong",
        },
    )
    assert log_resp.status_code == 201, log_resp.text

    # List workout logs
    logs_list = await client.get("/api/v1/workouts/logs", headers=headers)
    assert logs_list.status_code == 200
    assert logs_list.json()["total"] == 1

    # Progress summary
    progress = await client.get("/api/v1/workouts/progress", headers=headers)
    assert progress.status_code == 200
    assert progress.json()["total_workouts"] == 1
    assert progress.json()["total_minutes"] == 45

    # Check in to gym
    checkin = await client.post(
        "/api/v1/attendance/check-in",
        headers=headers,
        json={"source": "manual"},
    )
    assert checkin.status_code == 201, checkin.text

    # Duplicate same-day check-in returns 409
    dup_checkin = await client.post(
        "/api/v1/attendance/check-in",
        headers=headers,
        json={"source": "manual"},
    )
    assert dup_checkin.status_code == 409

    # Streak endpoint
    streak = await client.get("/api/v1/streaks/me", headers=headers)
    assert streak.status_code == 200
    streak_data = streak.json()
    assert streak_data["timezone"] == "America/New_York"
    assert streak_data["current_streak"] >= 1
    assert streak_data["longest_streak"] >= 1


@pytest.mark.asyncio
async def test_exercise_catalog_api_crud(client: AsyncClient) -> None:
    m1 = await register_and_login(client, email="ex1@example.com")
    m2 = await register_and_login(client, email="ex2@example.com")
    h1 = {"Authorization": f"Bearer {m1['access_token']}"}
    h2 = {"Authorization": f"Bearer {m2['access_token']}"}

    # Create exercise via API
    created = await client.post(
        "/api/v1/workouts/exercises",
        headers=h1,
        json={
            "name": "Bulgarian Split Squat",
            "category": "Legs",
            "muscle_group": "Quads & Glutes",
            "description": "Rear foot elevated single-leg squat.",
            "default_sets": 3,
            "default_reps": 10,
            "default_weight_kg": 16.0,
        },
    )
    assert created.status_code == 201, created.text
    ex_id = created.json()["id"]

    # Duplicate rejected
    dup = await client.post(
        "/api/v1/workouts/exercises",
        headers=h1,
        json={
            "name": "Bulgarian Split Squat",
            "category": "Legs",
            "muscle_group": "Quads & Glutes",
        },
    )
    assert dup.status_code == 409

    # List filtered by category
    listed = await client.get("/api/v1/workouts/exercises?category=Legs", headers=h2)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["name"] == "Bulgarian Split Squat"

    # Other member cannot delete
    forbidden = await client.delete(f"/api/v1/workouts/exercises/{ex_id}", headers=h2)
    assert forbidden.status_code == 403

    # Creator can delete
    deleted = await client.delete(f"/api/v1/workouts/exercises/{ex_id}", headers=h1)
    assert deleted.status_code == 200
