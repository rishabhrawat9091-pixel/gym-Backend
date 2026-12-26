"""Community challenge endpoints."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.social import (
    ChallengeCreate,
    ChallengeJoinRequest,
    ChallengeProgressRequest,
    ChallengeRead,
    LeaderboardEntry,
    ParticipantRead,
)
from app.models.member import MemberProfile
from app.models.social import Participant
from app.services.social_service import SocialService

router = APIRouter(prefix="/challenges", tags=["challenges"])


@router.post("", response_model=ChallengeRead, status_code=status.HTTP_201_CREATED)
async def create_challenge(
    payload: ChallengeCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChallengeRead:
    """Create a new community fitness challenge."""
    challenge = await SocialService(db).create_challenge(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return ChallengeRead.model_validate(challenge)


@router.get("", response_model=PaginatedResponse[ChallengeRead])
async def list_challenges(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ChallengeRead]:
    """List active challenges."""
    items, total = await SocialService(db).list_challenges(limit=limit, offset=offset)
    cards = []
    for challenge in items:
        rows = (await db.execute(select(Participant, MemberProfile.display_name).outerjoin(MemberProfile, MemberProfile.user_id == Participant.member_id).where(Participant.challenge_id == challenge.id))).all()
        cards.append({
            **ChallengeRead.model_validate(challenge).model_dump(mode="json"),
            "days_left": max(0, (challenge.ends_at.date() - datetime.now(timezone.utc).date()).days),
            "participants": [{"member_id": str(p.member_id), "display_name": name or "Member", "progress_value": p.progress_value, "leaderboard_opt_in": p.leaderboard_opt_in} for p, name in rows],
        })
    return PaginatedResponse(
        items=cards,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{challenge_id}/join",
    response_model=ParticipantRead,
    status_code=status.HTTP_201_CREATED,
)
async def join_challenge(
    challenge_id: uuid.UUID,
    payload: ChallengeJoinRequest = ChallengeJoinRequest(),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ParticipantRead:
    """Join a challenge with optional leaderboard opt-in."""
    participant = await SocialService(db).join_challenge(
        challenge_id, current_user.id, payload
    )
    return ParticipantRead.model_validate(participant)


@router.post("/{challenge_id}/progress", response_model=ParticipantRead)
async def log_challenge_progress(
    challenge_id: uuid.UUID,
    payload: ChallengeProgressRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ParticipantRead:
    """Log progress toward a joined challenge."""
    participant = await SocialService(db).log_challenge_progress(
        challenge_id, current_user.id, payload
    )
    return ParticipantRead.model_validate(participant)


@router.get("/{challenge_id}/leaderboard", response_model=PaginatedResponse[LeaderboardEntry])
async def get_leaderboard(
    challenge_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[LeaderboardEntry]:
    """Get opt-in leaderboard for a challenge."""
    items, total = await SocialService(db).get_leaderboard(
        challenge_id, limit=limit, offset=offset
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)
