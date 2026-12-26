"""Admin and Boss Bot dashboard schemas."""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class AttendanceMetricsRead(BaseModel):
    """Gym-wide attendance summary."""

    checkins_today_utc: int
    checkins_last_7_days: int
    active_members: int


class InactiveMemberRead(BaseModel):
    """Member with no recent attendance or workout log."""

    member_id: uuid.UUID
    display_name: str
    last_activity_at: Optional[datetime] = None


class ExpiringSubscriptionRead(BaseModel):
    """Active subscription approaching expiration."""

    subscription_id: uuid.UUID
    member_id: uuid.UUID
    plan_name: str
    ends_at: datetime


class TrainerLoadRead(BaseModel):
    """Trainer member load and AI chat volume."""

    trainer_id: uuid.UUID
    slug: str
    name: str
    active_members: int
    total_ai_messages: int


class FlaggedSafetyCaseRead(BaseModel):
    """Flagged AI safety chat or open moderation report."""

    source: str
    record_id: uuid.UUID
    member_id: Optional[uuid.UUID] = None
    reason: str
    created_at: datetime


class SafetyCasesResponse(BaseModel):
    """Combined flagged safety cases and open reports."""

    flagged_ai_chats: List[FlaggedSafetyCaseRead]
    open_reports: List[FlaggedSafetyCaseRead]


class BossBotSummaryResponse(BaseModel):
    """Boss Bot daily AI executive summary."""

    generated_at: datetime
    metrics: dict
    summary: str
