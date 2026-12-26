"""Streak endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.fitness import StreakRead
from app.services.fitness_service import FitnessService

router = APIRouter(prefix="/streaks", tags=["streaks"])


@router.get("/me", response_model=StreakRead)
async def get_my_streak(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreakRead:
    """Calculate and return the member's streak in their local timezone."""
    return await FitnessService(db).get_streak(current_user.id)
