"""Invite based friendships, nudges, and social activity feed."""

import secrets
import string
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, cast, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.fitness import Attendance, WorkoutLog
from app.models.member import MemberProfile
from app.models.social import ActivityEvent, ActivityType, Friendship, FriendshipStatus, InviteCode
from app.models.user import User

router = APIRouter(tags=["friends"])


class InviteAccept(BaseModel):
    code: str = Field(min_length=6, max_length=16, pattern=r"^[A-Z0-9]+$")


class NudgeRequest(BaseModel):
    friend_id: uuid.UUID


class ReactionRequest(BaseModel):
    target_user_id: uuid.UUID
    reaction: str = Field(pattern=r"^(heavy|respect|spot_me|skip_nahi)$")
    event_id: uuid.UUID | None = None


class RecoveryRequest(BaseModel):
    enabled: bool


class BriefingRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


async def _event(db: AsyncSession, user_id: uuid.UUID, event_type: ActivityType, metadata: dict) -> None:
    db.add(ActivityEvent(user_id=user_id, event_type=event_type, metadata_json=metadata))


@router.get("/friends")
async def get_friends(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    profile = (await db.execute(select(MemberProfile).where(MemberProfile.user_id == current_user.id))).scalar_one_or_none()
    try:
        today = datetime.now(ZoneInfo(profile.timezone if profile else "Asia/Kolkata")).date()
    except ZoneInfoNotFoundError:
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    rows = (await db.execute(select(Friendship).where(or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id)))).scalars().all()
    peers = {f.addressee_id if f.requester_id == current_user.id else f.requester_id for f in rows if f.status == FriendshipStatus.ACCEPTED}
    users = (await db.execute(select(User, MemberProfile).outerjoin(MemberProfile, MemberProfile.user_id == User.id).where(User.id.in_(peers)))).all() if peers else []
    done_ids = set((await db.execute(select(WorkoutLog.member_id).where(WorkoutLog.member_id.in_(peers), WorkoutLog.logged_date == today))).scalars().all()) if peers else set()
    pending = []
    for f in rows:
        if f.status == FriendshipStatus.PENDING and f.addressee_id == current_user.id:
            userrow = (await db.execute(select(User, MemberProfile).outerjoin(MemberProfile, MemberProfile.user_id == User.id).where(User.id == f.requester_id))).first()
            if userrow:
                pending.append({"friendship_id": str(f.id), "user_id": str(userrow[0].id), "display_name": userrow[1].display_name if userrow[1] else "Member"})
    attendance_rows = (await db.execute(select(Attendance.member_id, Attendance.checked_in_at).where(Attendance.member_id.in_(peers), Attendance.local_date == today))).all() if peers else []
    checked_in = {member_id: at for member_id, at in attendance_rows}
    # Active status comes only from a workout logged today, which is already visible in squad activity.
    workout_rows = (await db.execute(select(WorkoutLog.member_id, WorkoutLog.exercises).where(WorkoutLog.member_id.in_(peers), WorkoutLog.logged_date == today).order_by(WorkoutLog.created_at.desc()))).all() if peers else []
    workout_by_member = {}
    for member_id, exercises in workout_rows:
        workout_by_member.setdefault(member_id, exercises)
    recovery_rows = (await db.execute(select(ActivityEvent.user_id, ActivityEvent.metadata_json).where(ActivityEvent.user_id.in_(peers), ActivityEvent.event_type == ActivityType.RECOVERY_MODE).order_by(ActivityEvent.created_at.desc()))).all() if peers else []
    recovery = {}
    for member_id, metadata in recovery_rows:
        recovery.setdefault(member_id, bool(metadata.get("enabled")))
    friends_data = []
    for u, p in users:
        exercises = workout_by_member.get(u.id) or []
        exercise = exercises[0].get("name") if exercises and isinstance(exercises[0], dict) else None
        friends_data.append({"user_id": str(u.id), "display_name": p.display_name if p else "Member", "done_today": u.id in done_ids, "checked_in_at": checked_in.get(u.id).isoformat() if u.id in checked_in else None, "recovery": recovery.get(u.id, False), "exercise": exercise})
    mine = (await db.execute(select(ActivityEvent.metadata_json).where(ActivityEvent.user_id == current_user.id, ActivityEvent.event_type == ActivityType.RECOVERY_MODE).order_by(ActivityEvent.created_at.desc()).limit(1))).scalar_one_or_none()
    return {"friends": friends_data, "pending_requests": pending, "recovery": bool(mine and mine.get("enabled"))}


@router.post("/friends/invite", status_code=status.HTTP_201_CREATED)
async def create_invite(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(10))
    invite = InviteCode(code=code, created_by=current_user.id, expires_at=datetime.now(timezone.utc) + timedelta(days=7))
    db.add(invite)
    await db.commit()
    return {"code": code, "expires_at": invite.expires_at.isoformat()}


@router.post("/friends/accept", status_code=status.HTTP_201_CREATED)
async def accept_invite(payload: InviteAccept, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    invite = (await db.execute(select(InviteCode).where(InviteCode.code == payload.code, InviteCode.expires_at > datetime.now(timezone.utc)))).scalar_one_or_none()
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite code is invalid or expired")
    if invite.created_by == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot accept your own invite")
    existing = (await db.execute(select(Friendship).where(or_(and_(Friendship.requester_id == invite.created_by, Friendship.addressee_id == current_user.id), and_(Friendship.requester_id == current_user.id, Friendship.addressee_id == invite.created_by))))).scalar_one_or_none()
    if existing:
        if existing.status == FriendshipStatus.ACCEPTED:
            raise HTTPException(status_code=409, detail="Already friends")
        existing.status = FriendshipStatus.ACCEPTED
    else:
        db.add(Friendship(requester_id=invite.created_by, addressee_id=current_user.id, status=FriendshipStatus.ACCEPTED))
    await _event(db, current_user.id, ActivityType.FRIEND_ACCEPTED, {"friend_id": str(invite.created_by)})
    await db.commit()
    return {"accepted": True}


@router.post("/friends/nudge")
async def nudge_friend(payload: NudgeRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    friend = (await db.execute(select(Friendship).where(Friendship.status == FriendshipStatus.ACCEPTED, or_(and_(Friendship.requester_id == current_user.id, Friendship.addressee_id == payload.friend_id), and_(Friendship.addressee_id == current_user.id, Friendship.requester_id == payload.friend_id))))).scalar_one_or_none()
    if friend is None:
        raise HTTPException(status_code=404, detail="Accepted friend not found")
    profile = (await db.execute(select(MemberProfile).where(MemberProfile.user_id == current_user.id))).scalar_one_or_none()
    try:
        local_today = datetime.now(ZoneInfo(profile.timezone if profile else "Asia/Kolkata")).date()
        local_start = datetime.combine(local_today, datetime.min.time(), tzinfo=ZoneInfo(profile.timezone if profile else "Asia/Kolkata")).astimezone(timezone.utc)
    except ZoneInfoNotFoundError:
        local_start = datetime.combine(datetime.now(ZoneInfo("Asia/Kolkata")).date(), datetime.min.time(), tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc)
    prior = (await db.execute(select(ActivityEvent.id).where(ActivityEvent.user_id == current_user.id, ActivityEvent.event_type == ActivityType.NUDGE_SENT, ActivityEvent.created_at >= local_start, ActivityEvent.metadata_json["friend_id"].as_string() == str(payload.friend_id)))).scalar_one_or_none()
    if prior:
        raise HTTPException(status_code=429, detail="This friend was nudged today")
    await _event(db, current_user.id, ActivityType.NUDGE_SENT, {"friend_id": str(payload.friend_id)})
    await db.commit()
    return {"sent": True}


@router.post("/friends/reactions")
async def react_to_squad(payload: ReactionRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    friendship = (await db.execute(select(Friendship).where(Friendship.status == FriendshipStatus.ACCEPTED, or_(and_(Friendship.requester_id == current_user.id, Friendship.addressee_id == payload.target_user_id), and_(Friendship.addressee_id == current_user.id, Friendship.requester_id == payload.target_user_id))))).scalar_one_or_none()
    if payload.target_user_id != current_user.id and friendship is None:
        raise HTTPException(status_code=404, detail="Accepted friend not found")
    await _event(db, current_user.id, ActivityType.SPOTTER_REACTION, {"target_user_id": str(payload.target_user_id), "reaction": payload.reaction, "event_id": str(payload.event_id) if payload.event_id else None})
    await db.commit()
    return {"sent": True}


@router.put("/friends/recovery")
async def set_recovery(payload: RecoveryRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    await _event(db, current_user.id, ActivityType.RECOVERY_MODE, {"enabled": payload.enabled})
    await db.commit()
    return {"enabled": payload.enabled}


@router.post("/friends/briefing")
async def post_briefing(payload: BriefingRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    rows = (await db.execute(select(Friendship).where(Friendship.status == FriendshipStatus.ACCEPTED, or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id)))).scalars().all()
    visible = {current_user.id}
    visible.update(f.addressee_id if f.requester_id == current_user.id else f.requester_id for f in rows)
    db.add(ActivityEvent(user_id=current_user.id, event_type=ActivityType.GROUP_BRIEFING, metadata_json={"text": payload.text.strip(), "audience_ids": [str(item) for item in visible]}))
    await db.commit()
    return {"posted": True}


@router.get("/feed")
async def activity_feed(limit: int = Query(default=20, ge=1, le=20), current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.execute(select(Friendship).where(Friendship.status == FriendshipStatus.ACCEPTED, or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id)))).scalars().all()
    visible = {current_user.id}
    visible.update(f.addressee_id if f.requester_id == current_user.id else f.requester_id for f in rows)
    events = (await db.execute(select(ActivityEvent, MemberProfile.display_name).outerjoin(MemberProfile, MemberProfile.user_id == ActivityEvent.user_id).where(ActivityEvent.user_id.in_(visible)).order_by(ActivityEvent.created_at.desc()).limit(limit * 3))).all()
    events = [(event, name) for event, name in events if event.event_type != ActivityType.GROUP_BRIEFING or set(event.metadata_json.get("audience_ids", [])) & {str(current_user.id)}]
    return [{"id": str(e.id), "user_id": str(e.user_id), "display_name": name or "Member", "event_type": e.event_type.value, "metadata": e.metadata_json, "created_at": e.created_at.isoformat()} for e, name in events[:limit]]


@router.delete("/feed")
async def clear_my_activity(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    """Delete the current member's feed history while retaining recovery preference."""
    result = await db.execute(delete(ActivityEvent).where(
        ActivityEvent.user_id == current_user.id,
        cast(ActivityEvent.event_type, String) != ActivityType.RECOVERY_MODE.value,
    ))
    await db.commit()
    return {"deleted": result.rowcount or 0}
