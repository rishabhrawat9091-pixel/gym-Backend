"""Workout-backed gym floor data, presence, and spotter reactions."""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.fitness import Attendance, WorkoutLog
from app.models.member import MemberProfile
from app.models.social import (
    ActivityEvent, ActivityType, FloorPresence, Friendship, FriendshipStatus, WorkoutReaction,
)
from app.models.user import User

router = APIRouter(tags=["gym-floor"])


class PresenceUpdate(BaseModel):
    mode: Literal["on_floor", "recovery", "idle"]
    current_exercise: str | None = Field(default=None, max_length=120)


class ReactionCreate(BaseModel):
    target_type: Literal["workout"]
    target_id: uuid.UUID
    reaction_type: Literal["heavy", "respect", "spot_me", "skip_nahi"]


def _today_for(profile: MemberProfile | None) -> date:
    try:
        return datetime.now(ZoneInfo(profile.timezone if profile else "UTC")).date()
    except ZoneInfoNotFoundError:
        return datetime.now(timezone.utc).date()


def _sets(exercises: list[dict]) -> int:
    return sum(int(item.get("sets", 0) or 0) for item in exercises if isinstance(item, dict))


@router.get("/floor")
async def get_floor(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    profile = (await db.execute(select(MemberProfile).where(MemberProfile.user_id == current_user.id))).scalar_one_or_none()
    today = _today_for(profile)
    friendships = (await db.execute(select(Friendship).where(
        Friendship.status == FriendshipStatus.ACCEPTED,
        or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id),
    ))).scalars().all()
    peer_ids = {f.addressee_id if f.requester_id == current_user.id else f.requester_id for f in friendships}
    visible_ids = peer_ids | {current_user.id}

    profiles = (await db.execute(select(MemberProfile).where(MemberProfile.user_id.in_(visible_ids)))).scalars().all()
    profile_by_id = {p.user_id: p for p in profiles}
    presence_rows = (await db.execute(select(FloorPresence).where(FloorPresence.user_id.in_(visible_ids)))).scalars().all()
    presence_by_id = {p.user_id: p for p in presence_rows}
    checkins = (await db.execute(select(Attendance.member_id, Attendance.checked_in_at).where(
        Attendance.member_id.in_(visible_ids), Attendance.local_date == today,
    ))).all()
    checked_in = {member_id: checked_at for member_id, checked_at in checkins}
    week_start = today - timedelta(days=6)
    trained_ids = set((await db.execute(select(WorkoutLog.member_id).where(
        WorkoutLog.member_id.in_(visible_ids), WorkoutLog.logged_date == today,
    ).distinct())).scalars().all())
    own_week_dates = set((await db.execute(select(WorkoutLog.logged_date).where(
        WorkoutLog.member_id == current_user.id, WorkoutLog.logged_date >= week_start,
        WorkoutLog.logged_date <= today,
    ).distinct())).scalars().all())
    logs = (await db.execute(select(WorkoutLog).where(
        WorkoutLog.member_id.in_(visible_ids), WorkoutLog.logged_date >= week_start,
        WorkoutLog.logged_date <= today,
    ).order_by(WorkoutLog.created_at.desc()).limit(50))).scalars().all()
    total_workouts, total_minutes = (await db.execute(select(
        func.count(WorkoutLog.id), func.coalesce(func.sum(WorkoutLog.duration_min), 0),
    ).where(WorkoutLog.member_id == current_user.id))).one()
    days = [
        {"date": (today - timedelta(days=offset)).isoformat(),
         "label": (today - timedelta(days=offset)).strftime("%a"),
         "trained": (today - timedelta(days=offset)) in own_week_dates}
        for offset in range(6, -1, -1)
    ]

    users = (await db.execute(select(User, MemberProfile).outerjoin(
        MemberProfile, MemberProfile.user_id == User.id,
    ).where(User.id.in_(peer_ids)))).all() if peer_ids else []
    friends = []
    now = datetime.now(timezone.utc)
    for friend, friend_profile in users:
        saved_presence = presence_by_id.get(friend.id)
        fresh = bool(saved_presence and saved_presence.updated_at >= now - timedelta(minutes=20))
        mode = saved_presence.mode if saved_presence and (fresh or saved_presence.mode == "recovery") else "idle"
        if mode == "recovery":
            status = "recovery"
        elif mode == "on_floor":
            status = "on_floor"
        elif friend.id in checked_in:
            status = "checked_in"
        elif friend_profile and today.weekday() in (friend_profile.planned_days or []):
            status = "pending"
        else:
            status = "idle"
        friends.append({
            "user_id": str(friend.id),
            "display_name": friend_profile.display_name if friend_profile else "Member",
            "status": status,
            "current_exercise": saved_presence.current_exercise if fresh and mode == "on_floor" else None,
            "checked_in_at": checked_in[friend.id].isoformat() if friend.id in checked_in else None,
            "trained_today": friend.id in trained_ids,
        })

    own_presence = presence_by_id.get(current_user.id)
    workout_ids = [log.id for log in logs]
    reaction_rows = (await db.execute(select(
        WorkoutReaction.target_id, WorkoutReaction.reaction_type, func.count(WorkoutReaction.id),
    ).where(WorkoutReaction.target_type == "workout", WorkoutReaction.target_id.in_(workout_ids))
      .group_by(WorkoutReaction.target_id, WorkoutReaction.reaction_type))).all() if workout_ids else []
    reaction_counts: dict[str, dict[str, int]] = {}
    for target_id, reaction_type, count in reaction_rows:
        reaction_counts.setdefault(str(target_id), {})[reaction_type] = int(count)

    workout_feed = []
    for log in logs:
        workout_profile = profile_by_id.get(log.member_id)
        workout_feed.append({
            "id": str(log.id), "user_id": str(log.member_id),
            "display_name": workout_profile.display_name if workout_profile else "Member",
            "title": log.notes.removeprefix("AI Plan: ") if log.notes else "Training session",
            "duration_min": log.duration_min, "sets_count": _sets(log.exercises or []),
            "exercises": log.exercises or [], "notes": log.notes,
            "created_at": log.created_at.isoformat(),
            "reactions": reaction_counts.get(str(log.id), {}),
        })

    return {
        "me": {
            "mode": own_presence.mode if own_presence and (own_presence.updated_at >= now - timedelta(minutes=20) or own_presence.mode == "recovery") else "idle",
            "current_exercise": own_presence.current_exercise if own_presence and own_presence.updated_at >= now - timedelta(minutes=20) else None,
            "workouts_logged": int(total_workouts or 0), "minutes_logged": int(total_minutes or 0),
            "workouts_last_7_days": len(own_week_dates), "week": days,
        },
        "friends": friends,
        "workout_feed": workout_feed,
    }


@router.post("/floor/presence")
async def update_presence(payload: PresenceUpdate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    presence = (await db.execute(select(FloorPresence).where(FloorPresence.user_id == current_user.id))).scalar_one_or_none()
    previous_mode = presence.mode if presence else "idle"
    if presence is None:
        presence = FloorPresence(user_id=current_user.id, mode=payload.mode)
        db.add(presence)
    presence.mode = payload.mode
    presence.current_exercise = payload.current_exercise.strip() if payload.mode == "on_floor" and payload.current_exercise else None
    presence.updated_at = datetime.now(timezone.utc)
    if payload.mode != previous_mode and (payload.mode == "recovery" or previous_mode == "recovery"):
        db.add(ActivityEvent(user_id=current_user.id, event_type=ActivityType.RECOVERY_MODE,
                             metadata_json={"enabled": payload.mode == "recovery"}))
    await db.commit()
    return {"mode": presence.mode, "current_exercise": presence.current_exercise, "updated_at": presence.updated_at.isoformat()}


@router.post("/reactions")
async def react_to_workout(payload: ReactionCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    log = (await db.execute(select(WorkoutLog).where(WorkoutLog.id == payload.target_id))).scalar_one_or_none()
    if log is None:
        raise HTTPException(status_code=404, detail="Workout not found")
    if log.member_id != current_user.id:
        friendship = (await db.execute(select(Friendship.id).where(
            Friendship.status == FriendshipStatus.ACCEPTED,
            or_(and_(Friendship.requester_id == current_user.id, Friendship.addressee_id == log.member_id),
                and_(Friendship.addressee_id == current_user.id, Friendship.requester_id == log.member_id)),
        ))).scalar_one_or_none()
        if friendship is None:
            raise HTTPException(status_code=404, detail="Workout not found")
    reaction = (await db.execute(select(WorkoutReaction).where(
        WorkoutReaction.target_type == payload.target_type,
        WorkoutReaction.target_id == payload.target_id,
        WorkoutReaction.user_id == current_user.id,
    ))).scalar_one_or_none()
    if reaction is None:
        reaction = WorkoutReaction(target_type=payload.target_type, target_id=payload.target_id,
                                   user_id=current_user.id, reaction_type=payload.reaction_type)
        db.add(reaction)
    else:
        reaction.reaction_type = payload.reaction_type
    await db.commit()
    counts = (await db.execute(select(WorkoutReaction.reaction_type, func.count(WorkoutReaction.id)).where(
        WorkoutReaction.target_type == payload.target_type, WorkoutReaction.target_id == payload.target_id,
    ).group_by(WorkoutReaction.reaction_type))).all()
    return {"target_id": str(payload.target_id), "reaction_type": payload.reaction_type,
            "reactions": {kind: int(count) for kind, count in counts}}
