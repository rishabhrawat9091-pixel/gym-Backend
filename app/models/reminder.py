"""Reminders ORM model."""

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDMixin


class ReminderType(str, enum.Enum):
    """Supported reminder types."""

    WORKOUT = "workout"
    SUBSCRIPTION_EXPIRY = "subscription_expiry"


class ReminderChannel(str, enum.Enum):
    """Delivery channels (in-app first, push/email behind an interface)."""

    IN_APP = "in_app"
    PUSH = "push"
    EMAIL = "email"


class Reminder(UUIDMixin, TimestampMixin, Base):
    """Scheduled or delivered member reminder."""

    __tablename__ = "reminders"
    __table_args__ = (
        Index("ix_reminders_member_read_sched", "member_id", "read_at", "scheduled_for"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    reminder_type: Mapped[ReminderType] = mapped_column(
        SAEnum(
            ReminderType,
            name="reminder_type",
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    channel: Mapped[ReminderChannel] = mapped_column(
        SAEnum(
            ReminderChannel,
            name="reminder_channel",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=ReminderChannel.IN_APP,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
