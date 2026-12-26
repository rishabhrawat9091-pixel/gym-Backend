"""AI trainer chat (SSE), history, workout plan, and diet plan endpoints."""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.core.rate_limit import rate_limit_dependency
from app.db.session import get_db
from app.models.fitness import WorkoutLog
from app.models.member import Consent, ConsentType, MemberProfile
from app.models.social import FloorBriefing, Friendship, FriendshipStatus
from app.models.user import User
from app.schemas.ai import (
    AIChatMessageRead,
    AIChatRequest,
    DietPlanGenerateRequest,
    DietPlanRead,
    WorkoutPlanGenerateRequest,
    WorkoutPlanRead,
)
from app.schemas.common import PaginatedResponse
from app.services.ai_service import AIService
from app.services.llm import LLMProvider, get_llm_provider

router = APIRouter(prefix="/ai", tags=["ai"])


class FloorBriefingRequest(BaseModel):
    action: Literal["recap", "hype", "nudge", "session_plan", "compare_last_session", "squad_finisher"]
    friend_id: Optional[uuid.UUID] = None
    session_focus: Literal["full_body", "strength", "conditioning", "mobility"] = "full_body"
    participant_count: int = 1


@router.post("/floor-briefing", dependencies=[Depends(rate_limit_dependency)])
async def generate_floor_briefing(
    payload: FloorBriefingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> dict:
    """Generate coaching copy from the current member's consented, aggregated squad activity."""
    profile = (await db.execute(select(MemberProfile).where(MemberProfile.user_id == current_user.id))).scalar_one_or_none()
    consent_rows = (await db.execute(select(Consent).where(
        Consent.user_id == current_user.id, Consent.consent_type == ConsentType.AI_HEALTH_DATA,
    ).order_by(Consent.created_at.desc()).limit(1))).scalars().all()
    if not consent_rows or not consent_rows[0].granted or consent_rows[0].revoked_at:
        raise HTTPException(status_code=403, detail="AI health-data consent is required for floor coaching")
    if profile and profile.age is not None and profile.age < 18:
        guardian_rows = (await db.execute(select(Consent).where(
            Consent.user_id == current_user.id, Consent.consent_type == ConsentType.GUARDIAN,
        ).order_by(Consent.created_at.desc()).limit(1))).scalars().all()
        if not guardian_rows or not guardian_rows[0].granted or guardian_rows[0].revoked_at:
            raise HTTPException(status_code=403, detail="Guardian consent is required for AI floor coaching")

    friendship_rows = (await db.execute(select(Friendship).where(
        Friendship.status == FriendshipStatus.ACCEPTED,
        or_(Friendship.requester_id == current_user.id, Friendship.addressee_id == current_user.id),
    ))).scalars().all()
    peer_ids = {row.addressee_id if row.requester_id == current_user.id else row.requester_id for row in friendship_rows}
    if payload.action == "nudge" and payload.friend_id not in peer_ids:
        raise HTTPException(status_code=404, detail="Accepted friend not found")

    visible_ids = peer_ids | {current_user.id}
    consent_rows = (await db.execute(select(Consent).where(
        Consent.user_id.in_(visible_ids), Consent.consent_type == ConsentType.AI_HEALTH_DATA,
    ).order_by(Consent.created_at.desc()))).scalars().all()
    ai_consented_ids = {current_user.id}
    seen: set[uuid.UUID] = set()
    for consent in consent_rows:
        if consent.user_id not in seen:
            seen.add(consent.user_id)
            if consent.granted and consent.revoked_at is None:
                ai_consented_ids.add(consent.user_id)
    friend_profiles = (await db.execute(select(MemberProfile).where(
        MemberProfile.user_id.in_(ai_consented_ids - {current_user.id}),
    ))).scalars().all()
    minor_friend_ids = {friend_profile.user_id for friend_profile in friend_profiles
                        if friend_profile.age is not None and friend_profile.age < 18}
    guardian_consented_ids: set[uuid.UUID] = set()
    if minor_friend_ids:
        guardian_rows = (await db.execute(select(Consent).where(
            Consent.user_id.in_(minor_friend_ids), Consent.consent_type == ConsentType.GUARDIAN,
        ).order_by(Consent.created_at.desc()))).scalars().all()
        guardian_seen: set[uuid.UUID] = set()
        for consent in guardian_rows:
            if consent.user_id not in guardian_seen:
                guardian_seen.add(consent.user_id)
                if consent.granted and consent.revoked_at is None:
                    guardian_consented_ids.add(consent.user_id)
    adult_friend_ids = {friend_profile.user_id for friend_profile in friend_profiles
                        if friend_profile.age is None or friend_profile.age >= 18}
    consented_ids = {current_user.id} | adult_friend_ids | guardian_consented_ids

    now = datetime.now(timezone.utc)
    today = now.date()
    week_start = today - timedelta(days=6)
    logs = (await db.execute(select(WorkoutLog).where(
        WorkoutLog.member_id.in_(consented_ids), WorkoutLog.logged_date >= week_start,
        WorkoutLog.logged_date <= today,
    ).order_by(WorkoutLog.created_at.desc()).limit(100))).scalars().all()
    from app.models.social import FloorPresence
    presence_rows = (await db.execute(select(FloorPresence.mode).where(
        FloorPresence.user_id.in_(consented_ids), FloorPresence.mode == "recovery",
        FloorPresence.updated_at >= now - timedelta(minutes=20),
    ))).all()
    today_count = (await db.execute(select(func.count(func.distinct(WorkoutLog.member_id))).where(
        WorkoutLog.member_id.in_(consented_ids), WorkoutLog.logged_date == today,
    ))).scalar_one()
    team_week_count = (await db.execute(select(func.count(WorkoutLog.id)).where(
        WorkoutLog.member_id.in_(consented_ids), WorkoutLog.logged_date >= week_start,
        WorkoutLog.logged_date <= today,
    ))).scalar_one()
    proof = None
    if logs:
        latest = logs[0]
        proof = {
            "duration_min": latest.duration_min,
            "exercise_names": [item.get("name", "Exercise") for item in (latest.exercises or []) if isinstance(item, dict)],
            "sets": sum(int(item.get("sets", 0) or 0) for item in (latest.exercises or []) if isinstance(item, dict)),
            "logged_at": latest.created_at.isoformat(),
        }
    action_guidance = {
        "recap": "Write a concise locker-room recap of the aggregate activity.",
        "hype": "Write a lively, respectful locker-room hype message in 2-3 sentences.",
        "nudge": "Write one warm, no-pressure one-sentence invitation to train today. Do not mention any personal or health information.",
        "session_plan": "Return exactly 3 short plain-text lines, maximum 45 words total. Line 1: session focus and duration. Line 2: only 3 exercises, each with explicit sets × reps (or timed intervals), separated by semicolons. Line 3: one short scaling note for the selected group size. No warm-up breakdown, finisher, long explanation, Markdown, table, HTML, or invitation text. Use the requested focus and participant count. Never mention individual friend details or claim anyone agreed to train.",
        "compare_last_session": "Compare the two latest sessions supplied, focusing only on exercise names, duration and sets. If fewer than two exist, say so plainly.",
        "squad_finisher": "Suggest one safe, equipment-flexible finisher for a mixed-ability squad. Give an easy option and a lower-impact option.",
    }
    prompt_data: dict = {
        "consented_squad_size": len(consented_ids),
        "people_who_trained_today": int(today_count or 0),
        "people_on_recovery": len(presence_rows),
        "team_workouts_last_7_days": int(team_week_count or 0),
    }
    if payload.action == "session_plan":
        prompt_data["requested_session_focus"] = payload.session_focus
        prompt_data["interested_participant_count"] = max(1, min(payload.participant_count, 20))
    if payload.action in {"recap", "hype"}:
        prompt_data["latest_workout_proof"] = proof
    if payload.action == "compare_last_session":
        own_logs = (await db.execute(select(WorkoutLog).where(
            WorkoutLog.member_id == current_user.id,
        ).order_by(WorkoutLog.created_at.desc()).limit(2))).scalars().all()
        prompt_data["your_two_latest_sessions"] = [
            {"duration_min": item.duration_min, "exercises": item.exercises or [], "logged_at": item.created_at.isoformat()}
            for item in own_logs
        ]
    messages = [
        {"role": "system", "content": "You are a supportive gym floor coach. Use only the supplied JSON. Do not infer identity, diagnoses, injuries, body metrics, or private health details. Follow formatting instructions exactly. Keep output compact, clear, and practical."},
        {"role": "user", "content": f"{action_guidance[payload.action]}\nAggregated workout data: {prompt_data}"},
    ]
    result = await llm.generate_text(messages=messages, temperature=0.65)
    text = result.content.strip()
    if not text:
        raise HTTPException(status_code=503, detail="AI floor coach returned an empty response")
    if payload.action == "session_plan":
        # Keep older or non-compliant model responses compact in the UI and DMs.
        words = text.split()
        if len(words) > 55:
            text = " ".join(words[:55]).rstrip(" ,;:-") + "…"
    squad_key = hashlib.sha256("|".join(sorted(str(item) for item in visible_ids)).encode()).hexdigest()
    db.add(FloorBriefing(squad_key=squad_key, user_id=current_user.id, action=payload.action, briefing_text=text))
    await db.commit()
    return {"text": text, "action": payload.action}


@router.post(
    "/chat",
    dependencies=[Depends(rate_limit_dependency)],
)
async def stream_ai_chat(
    payload: AIChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> StreamingResponse:
    """Stream an AI trainer chat response over Server-Sent Events (SSE)."""
    stream = await AIService(db, llm).stream_chat(
        member_id=current_user.id,
        user_message=payload.message,
        ip_address=get_client_ip(request),
    )
    return StreamingResponse(stream, media_type="text/event-stream")


@router.get("/history", response_model=PaginatedResponse[AIChatMessageRead])
async def get_ai_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PaginatedResponse[AIChatMessageRead]:
    """Get paginated AI chat history for the authenticated member."""
    items, total = await AIService(db, llm).get_history(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[AIChatMessageRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/plans/workout",
    response_model=WorkoutPlanRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency)],
)
async def generate_workout_plan(
    payload: WorkoutPlanGenerateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> WorkoutPlanRead:
    """Generate and save a structured JSON workout plan from user profile data."""
    plan = await AIService(db, llm).generate_workout_plan(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return AIService.to_workout_plan_read(plan)


@router.get("/plans/workout/current", response_model=Optional[WorkoutPlanRead])
async def get_current_workout_plan(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> Optional[WorkoutPlanRead]:
    """Return active AI workout plan, automatically rotating via AI after 30 days."""
    return await AIService(db, llm).get_current_workout_plan(
        current_user.id, ip_address=get_client_ip(request)
    )


@router.get("/plans/workout", response_model=PaginatedResponse[WorkoutPlanRead])
async def list_workout_plans(
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PaginatedResponse[WorkoutPlanRead]:
    """List saved AI workout plans for the authenticated member."""
    items, total = await AIService(db, llm).list_workout_plans(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[AIService.to_workout_plan_read(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/plans/diet",
    response_model=DietPlanRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency)],
)
async def generate_diet_plan(
    payload: DietPlanGenerateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> DietPlanRead:
    """Generate and save a structured JSON diet plan."""
    plan = await AIService(db, llm).generate_diet_plan(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return DietPlanRead.model_validate(plan)


@router.get("/plans/diet", response_model=PaginatedResponse[DietPlanRead])
async def list_diet_plans(
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PaginatedResponse[DietPlanRead]:
    """List saved AI diet plans for the authenticated member."""
    items, total = await AIService(db, llm).list_diet_plans(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[DietPlanRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
