"""Workout logs, gym attendance, and streaks ORM models."""

import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin, utc_now

JSONType = JSON().with_variant(JSONB(), "postgresql")


class WorkoutLog(UUIDMixin, TimestampMixin, Base):
    """Logged workout session for a member."""

    __tablename__ = "workout_logs"
    __table_args__ = (Index("ix_workout_logs_member_date", "member_id", "logged_date"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    workout_plan_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    logged_date: Mapped[date] = mapped_column(Date, nullable=False)
    exercises: Mapped[List[Dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class Attendance(UUIDMixin, TimestampMixin, Base):
    """Daily gym check-in record in member's local timezone."""

    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("member_id", "local_date", name="uq_attendance_member_local_date"),
        Index("ix_attendance_member_date", "member_id", "local_date"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    checked_in_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)


class Streak(UUIDMixin, TimestampMixin, Base):
    """Calculated workout/attendance streak for a member."""

    __tablename__ = "streaks"

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    current_streak: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    longest_streak: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_completed_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    evaluated_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class Exercise(UUIDMixin, TimestampMixin, Base):
    """Exercise catalog entry stored in database and served via API."""

    __tablename__ = "exercises"
    __table_args__ = (Index("ix_exercises_category_active", "category", "is_active"),)

    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    muscle_group: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    default_sets: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    default_reps: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    default_weight_kg: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
