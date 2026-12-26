"""Reminders endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.reminder import ReminderCreate, ReminderRead
from app.services.reminder_service import ReminderService

router = APIRouter(prefix="/reminders", tags=["reminders"])


@router.get("", response_model=PaginatedResponse[ReminderRead])
async def list_my_reminders(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ReminderRead]:
    """List the authenticated member's reminders."""
    items, total = await ReminderService(db).list_my_reminders(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[ReminderRead.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ReminderRead, status_code=status.HTTP_201_CREATED)
async def create_workout_reminder(
    payload: ReminderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReminderRead:
    """Schedule a workout reminder."""
    reminder = await ReminderService(db).create_workout_reminder(current_user.id, payload)
    return ReminderRead.model_validate(reminder)


@router.patch("/{reminder_id}/read", response_model=ReminderRead)
async def mark_reminder_read(
    reminder_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReminderRead:
    """Mark an in-app reminder as read."""
    reminder = await ReminderService(db).mark_read(reminder_id, current_user.id)
    return ReminderRead.model_validate(reminder)
