"""AI workout plans, diet plans, chat history, and token usage ORM models."""

import enum
import uuid
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin

JSONType = JSON().with_variant(JSONB(), "postgresql")


class ChatRole(str, enum.Enum):
    """AI chat message sender role."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class WorkoutPlan(UUIDMixin, TimestampMixin, Base):
    """AI-generated structured workout plan."""

    __tablename__ = "workout_plans"
    __table_args__ = (Index("ix_workout_plans_member_active", "member_id", "is_active"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    trainer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trainers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    plan_json: Mapped[Dict[str, Any]] = mapped_column(JSONType, nullable=False)
    planned_days: Mapped[List[int]] = mapped_column(JSONType, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DietPlan(UUIDMixin, TimestampMixin, Base):
    """AI-generated structured diet plan."""

    __tablename__ = "diet_plans"
    __table_args__ = (Index("ix_diet_plans_member_active", "member_id", "is_active"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    trainer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trainers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    daily_calories: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    plan_json: Mapped[Dict[str, Any]] = mapped_column(JSONType, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AIChat(UUIDMixin, TimestampMixin, Base):
    """Persisted AI trainer chat messages and safety flags."""

    __tablename__ = "ai_chats"
    __table_args__ = (
        Index("ix_ai_chats_member_created", "member_id", "created_at"),
        Index("ix_ai_chats_safety_flagged", "safety_flagged"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    trainer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trainers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role: Mapped[ChatRole] = mapped_column(
        SAEnum(ChatRole, name="chat_role", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    safety_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    safety_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class AIUsage(UUIDMixin, TimestampMixin, Base):
    """Daily AI token usage per member (UTC)."""

    __tablename__ = "ai_usage"
    __table_args__ = (
        UniqueConstraint("member_id", "usage_date", name="uq_ai_usage_member_date"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requests_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
