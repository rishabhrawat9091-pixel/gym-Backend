"""Gym attendance check-in endpoints."""

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.fitness import AttendanceCheckInRequest, AttendanceRead
from app.services.fitness_service import FitnessService

router = APIRouter(prefix="/attendance", tags=["attendance"])


@router.post(
    "/check-in",
    response_model=AttendanceRead,
    status_code=status.HTTP_201_CREATED,
)
async def check_in(
    payload: AttendanceCheckInRequest = AttendanceCheckInRequest(),
    request: Request = None,  # type: ignore[assignment]
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AttendanceRead:
    """Check in to the gym for today in the member's local timezone."""
    att = await FitnessService(db).check_in(
        current_user.id,
        source=payload.source,
        ip_address=get_client_ip(request) if request else None,
    )
    return AttendanceRead.model_validate(att)


@router.get("", response_model=PaginatedResponse[AttendanceRead])
async def list_attendance(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AttendanceRead]:
    """List the authenticated member's attendance history."""
    items, total = await FitnessService(db).list_attendance(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[AttendanceRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
