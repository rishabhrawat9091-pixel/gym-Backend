"""AI trainer persona and assignment endpoints."""

from typing import List

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user, require_admin
from app.core.cache import cache
from app.db.session import get_db
from app.models.user import User
from app.schemas.trainer import AssignmentRead, ReassignTrainerRequest, TrainerRead
from app.services.trainer_service import TrainerService

router = APIRouter(prefix="/trainers", tags=["trainers"])


@router.get("", response_model=List[TrainerRead])
async def list_trainers(
    db: AsyncSession = Depends(get_db),
) -> List[TrainerRead]:
    """List the 3 AI trainer personas (Redis-cached)."""
    cache_key = "trainers:list"
    cached = await cache.get_json(cache_key)
    if cached is not None:
        return [TrainerRead.model_validate(t) for t in cached]
    trainers = await TrainerService(db).list_trainers()
    result = [TrainerRead.model_validate(t) for t in trainers]
    await cache.set_json(cache_key, [t.model_dump(mode="json") for t in result], ttl_seconds=3600)
    return result


@router.get("/me", response_model=AssignmentRead)
async def get_my_trainer(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssignmentRead:
    """Get the member's assigned AI trainer (balanced auto-assign if unassigned)."""
    assignment = await TrainerService(db).get_or_assign_trainer(current_user.id)
    return AssignmentRead.model_validate(assignment)


@router.post("/reassign", response_model=AssignmentRead)
async def reassign_trainer(
    payload: ReassignTrainerRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AssignmentRead:
    """Reassign a member to a specific AI trainer (admin only)."""
    assignment = await TrainerService(db).reassign_member(
        member_id=payload.member_id,
        trainer_id=payload.trainer_id,
        admin_id=admin_user.id,
        ip_address=get_client_ip(request),
    )
    return AssignmentRead.model_validate(assignment)
