"""Workout logging, progress, and exercise catalog endpoints."""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.core.cache import cache
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.fitness import (
    ExerciseCatalogCreate,
    ExerciseCatalogRead,
    WorkoutLogCreate,
    WorkoutLogRead,
    WorkoutProgressRead,
)
from app.services.fitness_service import FitnessService

router = APIRouter(prefix="/workouts", tags=["workouts"])


@router.post(
    "/logs",
    response_model=WorkoutLogRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_workout_log(
    payload: WorkoutLogCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutLogRead:
    """Log a completed workout session."""
    log = await FitnessService(db).log_workout(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return WorkoutLogRead.model_validate(log)


@router.get("/logs", response_model=PaginatedResponse[WorkoutLogRead])
async def list_workout_logs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[WorkoutLogRead]:
    """List the authenticated member's workout logs."""
    items, total = await FitnessService(db).list_workout_logs(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[WorkoutLogRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/progress", response_model=WorkoutProgressRead)
async def get_workout_progress(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkoutProgressRead:
    """Get aggregated workout progress metrics."""
    return await FitnessService(db).get_progress(current_user.id)


@router.get("/exercises", response_model=PaginatedResponse[ExerciseCatalogRead])
async def list_exercises(
    category: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ExerciseCatalogRead]:
    """List exercises from the database catalog (Redis-cached), optionally filtered by category."""
    cache_key = f"exercises:list:{(category or 'all').lower()}:{limit}:{offset}"
    cached = await cache.get_json(cache_key)
    if cached is not None:
        return PaginatedResponse[ExerciseCatalogRead].model_validate(cached)

    items, total = await FitnessService(db).list_exercises(
        category=category, limit=limit, offset=offset
    )
    response = PaginatedResponse(
        items=[ExerciseCatalogRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
    await cache.set_json(cache_key, response.model_dump(mode="json"))
    return response


@router.post(
    "/exercises",
    response_model=ExerciseCatalogRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_exercise(
    payload: ExerciseCatalogCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExerciseCatalogRead:
    """Add a new exercise to the database catalog."""
    exercise = await FitnessService(db).create_exercise(
        payload, user=current_user, ip_address=get_client_ip(request)
    )
    return ExerciseCatalogRead.model_validate(exercise)


@router.delete("/exercises/{exercise_id}", response_model=MessageResponse)
async def delete_exercise(
    exercise_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an exercise from the catalog (creator or admin only)."""
    await FitnessService(db).delete_exercise(
        exercise_id, user=current_user, ip_address=get_client_ip(request)
    )
    return MessageResponse(message="Exercise deleted")
