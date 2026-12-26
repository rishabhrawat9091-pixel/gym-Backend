"""Reminder schemas."""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.reminder import ReminderChannel, ReminderType


class ReminderCreate(BaseModel):
    """Create a workout reminder."""

    title: str = Field(min_length=2, max_length=160)
    body: str = Field(min_length=2, max_length=500)
    scheduled_for: datetime
    channel: ReminderChannel = ReminderChannel.IN_APP


class ReminderRead(BaseModel):
    """Reminder representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    reminder_type: ReminderType
    channel: ReminderChannel
    title: str
    body: str
    scheduled_for: datetime
    sent_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    created_at: datetime
