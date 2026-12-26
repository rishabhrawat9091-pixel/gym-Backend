"""Schemas for challenges, direct chat, blocks, reports, and music playlists."""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from app.models.social import ChallengeMetric, MusicPlatform, ReportCategory, ReportStatus


class ChallengeCreate(BaseModel):
    """Create a community fitness challenge."""

    title: str = Field(min_length=3, max_length=160)
    description: Optional[str] = Field(default=None, max_length=500)
    metric: ChallengeMetric
    target_value: int = Field(ge=1, le=100000)
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode="after")
    def validate_dates(self) -> "ChallengeCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class ChallengeRead(BaseModel):
    """Challenge representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    creator_id: uuid.UUID
    title: str
    description: Optional[str] = None
    metric: ChallengeMetric
    target_value: int
    starts_at: datetime
    ends_at: datetime
    is_active: bool


class ChallengeJoinRequest(BaseModel):
    """Join a challenge with optional leaderboard opt-in."""

    leaderboard_opt_in: bool = False


class ChallengeProgressRequest(BaseModel):
    """Increment challenge progress."""

    delta: int = Field(ge=1, le=10000)


class ParticipantRead(BaseModel):
    """Challenge participant state."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    challenge_id: uuid.UUID
    member_id: uuid.UUID
    progress_value: int
    leaderboard_opt_in: bool
    joined_at: datetime


class LeaderboardEntry(BaseModel):
    """Opted-in leaderboard row."""

    rank: int
    member_id: uuid.UUID
    display_name: str
    progress_value: int


class DirectMessageRead(BaseModel):
    """Direct message representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sender_id: uuid.UUID
    recipient_id: uuid.UUID
    content: str
    read_at: Optional[datetime] = None
    created_at: datetime


class ReportCreate(BaseModel):
    """Report a member or message."""

    reported_user_id: Optional[uuid.UUID] = None
    message_id: Optional[uuid.UUID] = None
    category: ReportCategory = ReportCategory.ABUSE
    reason: str = Field(min_length=5, max_length=500)


class ReportRead(BaseModel):
    """Report representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reporter_id: uuid.UUID
    reported_user_id: Optional[uuid.UUID] = None
    message_id: Optional[uuid.UUID] = None
    category: ReportCategory
    reason: str
    status: ReportStatus
    created_at: datetime


class PlaylistCreate(BaseModel):
    """Create a playlist link (no audio hosting)."""

    title: str = Field(min_length=2, max_length=160)
    platform: MusicPlatform = MusicPlatform.SPOTIFY
    url: HttpUrl
    mood_tag: Optional[str] = Field(default=None, max_length=64)
    is_public: bool = True


class PlaylistRead(BaseModel):
    """Playlist link representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_by: uuid.UUID
    title: str
    platform: MusicPlatform
    url: str
    mood_tag: Optional[str] = None
    is_public: bool
    created_at: datetime
