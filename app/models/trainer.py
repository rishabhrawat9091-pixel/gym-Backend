"""AI Trainer personas and member assignment ORM models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDMixin, utc_now


class AssignedBy(str, enum.Enum):
    """How a trainer assignment was created."""

    AUTO = "auto"
    ADMIN = "admin"


class Trainer(UUIDMixin, TimestampMixin, Base):
    """AI Trainer persona."""

    __tablename__ = "trainers"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialty: Mapped[str] = mapped_column(String(255), nullable=False)
    persona_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Assignment(UUIDMixin, TimestampMixin, Base):
    """Member-to-trainer assignment."""

    __tablename__ = "assignments"
    __table_args__ = (
        Index("ix_assignments_trainer_active", "trainer_id", "is_active"),
        Index("ix_assignments_member_active", "member_id", "is_active"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    trainer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trainers.id", ondelete="CASCADE"),
        nullable=False,
    )
    assigned_by: Mapped[AssignedBy] = mapped_column(
        SAEnum(AssignedBy, name="assigned_by", values_callable=lambda e: [x.value for x in e]),
        default=AssignedBy.AUTO,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    trainer: Mapped["Trainer"] = relationship("Trainer")
