"""AI chat, workout plan, and diet plan schemas (including LLM JSON validation)."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.ai import ChatRole


class AIChatRequest(BaseModel):
    """Member message to their assigned AI trainer."""

    message: str = Field(min_length=1, max_length=2000)


class AIChatMessageRead(BaseModel):
    """Persisted AI chat message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    trainer_id: uuid.UUID
    role: ChatRole
    content: str
    safety_flagged: bool
    safety_reason: Optional[str] = None
    created_at: datetime


class WorkoutPlanGenerateRequest(BaseModel):
    """Request to generate an AI workout plan."""

    focus: Optional[str] = Field(default=None, max_length=200)
    days_per_week: Optional[int] = Field(default=None, ge=1, le=6)


class PlannedExercise(BaseModel):
    """Single exercise inside an AI-generated workout day."""

    name: str = Field(min_length=1, max_length=120)
    sets: int = Field(ge=1, le=12)
    reps: str = Field(min_length=1, max_length=32)
    rest_seconds: int = Field(ge=15, le=300)


class PlannedWorkoutDay(BaseModel):
    """Single day inside an AI-generated workout plan."""

    day_of_week: int = Field(ge=0, le=6)
    focus: str = Field(min_length=1, max_length=120)
    exercises: List[PlannedExercise] = Field(min_length=1, max_length=15)


class WorkoutPlanPayload(BaseModel):
    """Validated JSON structure returned by LLM for a workout plan."""

    title: str = Field(min_length=2, max_length=200)
    days: List[PlannedWorkoutDay] = Field(min_length=1, max_length=7)
    safety_notes: List[str] = Field(default_factory=list)


class WorkoutPlanRead(BaseModel):
    """Saved workout plan response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    trainer_id: uuid.UUID
    title: str
    plan_json: Dict[str, Any]
    planned_days: List[int]
    is_active: bool
    created_at: datetime
    rotation_due_at: Optional[datetime] = None
    days_until_rotation: Optional[int] = None
    was_auto_rotated: bool = False


class DietPlanGenerateRequest(BaseModel):
    """Request to generate an AI diet plan."""

    goal_override: Optional[str] = Field(default=None, max_length=200)
    meals_per_day: int = Field(default=3, ge=2, le=6)


class PlannedMeal(BaseModel):
    """Single meal inside an AI-generated diet plan."""

    name: str = Field(min_length=1, max_length=120)
    items: List[str] = Field(min_length=1, max_length=15)
    protein_g: Optional[int] = Field(default=None, ge=0, le=300)


class DietPlanPayload(BaseModel):
    """Validated JSON structure returned by LLM for a diet plan."""

    title: str = Field(min_length=2, max_length=200)
    daily_calories: Optional[int] = Field(default=None, ge=1200, le=6000)
    meals: List[PlannedMeal] = Field(min_length=2, max_length=6)
    hydration_notes: str = Field(default="Drink water consistently throughout the day.")
    safety_notes: List[str] = Field(default_factory=list)

    @field_validator("daily_calories")
    @classmethod
    def prevent_crash_diet(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value < 1200:
            raise ValueError("daily_calories cannot be below 1200 kcal (no crash diets)")
        return value


class DietPlanRead(BaseModel):
    """Saved diet plan response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    trainer_id: uuid.UUID
    title: str
    daily_calories: Optional[int] = None
    plan_json: Dict[str, Any]
    is_active: bool
    created_at: datetime
