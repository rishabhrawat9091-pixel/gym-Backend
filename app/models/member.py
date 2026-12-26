"""Member profile and consent ORM models."""

import enum
import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, Float, ForeignKey, Index, Integer, JSON, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin

JSONType = JSON().with_variant(JSONB(), "postgresql")


class ConsentType(str, enum.Enum):
    """Types of member consent."""

    AI_HEALTH_DATA = "ai_health_data"
    GUARDIAN = "guardian"


class MemberProfile(UUIDMixin, TimestampMixin, Base):
    """Member fitness and health profile."""

    __tablename__ = "member_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Member")
    age: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height_cm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    goal: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    diet_preference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    injuries: Mapped[List[str]] = mapped_column(JSONType, default=list, nullable=False)
    conditions: Mapped[List[str]] = mapped_column(JSONType, default=list, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    planned_days: Mapped[List[int]] = mapped_column(
        JSONType, default=lambda: [0, 2, 4], nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="profile")


class Consent(UUIDMixin, TimestampMixin, Base):
    """Member consent records for AI health data and under-18 guardian approval."""

    __tablename__ = "consents"
    __table_args__ = (Index("ix_consents_user_type", "user_id", "consent_type"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    consent_type: Mapped[ConsentType] = mapped_column(
        SAEnum(ConsentType, name="consent_type", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
    )
    granted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    guardian_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    guardian_contact: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    granted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship("User", back_populates="consents")
