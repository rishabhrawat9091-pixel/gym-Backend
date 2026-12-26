"""Workout logs, attendance, and streak schemas."""

import uuid
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ExerciseEntry(BaseModel):
    """Single exercise entry inside a workout log."""

    name: str = Field(min_length=1, max_length=120)
    sets: int = Field(ge=1, le=50)
    reps: int = Field(ge=1, le=500)
    weight_kg: Optional[float] = Field(default=None, ge=0, le=1000)


class WorkoutLogCreate(BaseModel):
    """Log a completed workout."""

    workout_plan_id: Optional[uuid.UUID] = None
    logged_date: Optional[date] = None
    exercises: List[ExerciseEntry] = Field(default_factory=list, max_length=50)
    duration_min: int = Field(ge=1, le=600)
    notes: Optional[str] = Field(default=None, max_length=500)


class WorkoutLogRead(BaseModel):
    """Workout log response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    workout_plan_id: Optional[uuid.UUID] = None
    logged_date: date
    exercises: List[ExerciseEntry]
    duration_min: int
    notes: Optional[str] = None
    created_at: datetime


class WorkoutProgressRead(BaseModel):
    """Aggregated workout progress metrics."""

    total_workouts: int
    total_minutes: int
    avg_duration_min: float
    workouts_last_7_days: int
    workouts_last_30_days: int


class AttendanceCheckInRequest(BaseModel):
    """Gym check-in payload."""

    source: str = Field(default="manual", pattern="^(manual|qr)$")


class AttendanceRead(BaseModel):
    """Gym check-in record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    checked_in_at: datetime
    local_date: date
    source: str


class StreakRead(BaseModel):
    """Timezone-aware streak response."""

    member_id: uuid.UUID
    timezone: str
    planned_days: List[int]
    current_streak: int
    longest_streak: int
    last_completed_date: Optional[date] = None
    evaluated_date: date


class ExerciseCatalogCreate(BaseModel):
    """Create a new exercise in the catalog via API."""

    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=64)
    muscle_group: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=400)
    default_sets: int = Field(default=3, ge=1, le=20)
    default_reps: int = Field(default=10, ge=1, le=500)
    default_weight_kg: float = Field(default=0.0, ge=0, le=1000)


class ExerciseCatalogRead(BaseModel):
    """Exercise catalog item returned by API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    category: str
    muscle_group: str
    description: str
    default_sets: int
    default_reps: int
    default_weight_kg: float
    created_by: Optional[uuid.UUID] = None
    is_active: bool
    created_at: datetime
