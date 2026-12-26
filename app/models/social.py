"""Challenges, direct messages, blocks, reports, and music playlists ORM models."""

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    JSON,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB

from app.db.base import Base, TimestampMixin, UUIDMixin, utc_now


class ChallengeMetric(str, enum.Enum):
    """Supported challenge progress metrics."""

    WORKOUTS = "workouts"
    ATTENDANCE = "attendance"
    MINUTES = "minutes"


class FriendshipStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"


class ActivityType(str, enum.Enum):
    WORKOUT_COMPLETED = "workout_completed"
    CHALLENGE_JOINED = "challenge_joined"
    CHALLENGE_PROGRESS = "challenge_progress"
    NUDGE_SENT = "nudge_sent"
    FRIEND_ACCEPTED = "friend_accepted"
    SPOTTER_REACTION = "spotter_reaction"
    RECOVERY_MODE = "recovery_mode"
    GROUP_BRIEFING = "group_briefing"


class Friendship(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "friendships"
    __table_args__ = (UniqueConstraint("requester_id", "addressee_id", name="uq_friendships_pair"),)
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    addressee_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[FriendshipStatus] = mapped_column(SAEnum(FriendshipStatus, name="friendship_status", values_callable=lambda e: [x.value for x in e]), default=FriendshipStatus.PENDING, nullable=False)


class InviteCode(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "invite_codes"
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ActivityEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "activity_events"
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[ActivityType] = mapped_column(SAEnum(ActivityType, name="activity_type", values_callable=lambda e: [x.value for x in e]), nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON().with_variant(JSONB(), "postgresql"), default=dict, nullable=False)


class ReportCategory(str, enum.Enum):
    """Report categories."""

    ABUSE = "abuse"
    SAFETY = "safety"
    OTHER = "other"


class ReportStatus(str, enum.Enum):
    """Moderation report status."""

    OPEN = "open"
    REVIEWED = "reviewed"
    RESOLVED = "resolved"


class MusicPlatform(str, enum.Enum):
    """Supported external playlist platforms."""

    SPOTIFY = "spotify"
    APPLE_MUSIC = "apple_music"
    YOUTUBE = "youtube"
    OTHER = "other"


class Challenge(UUIDMixin, TimestampMixin, Base):
    """Community fitness challenge."""

    __tablename__ = "challenges"
    __table_args__ = (Index("ix_challenges_active_ends", "is_active", "ends_at"),)

    creator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    metric: Mapped[ChallengeMetric] = mapped_column(
        SAEnum(
            ChallengeMetric,
            name="challenge_metric",
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    target_value: Mapped[int] = mapped_column(Integer, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Participant(UUIDMixin, TimestampMixin, Base):
    """Member participation in a challenge."""

    __tablename__ = "participants"
    __table_args__ = (
        UniqueConstraint("challenge_id", "member_id", name="uq_participant_challenge_member"),
        Index(
            "ix_participants_leaderboard",
            "challenge_id",
            "leaderboard_opt_in",
            "progress_value",
        ),
    )

    challenge_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("challenges.id", ondelete="CASCADE"),
        nullable=False,
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    progress_value: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    leaderboard_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DirectMessage(UUIDMixin, TimestampMixin, Base):
    """Member-to-member direct message."""

    __tablename__ = "direct_messages"
    __table_args__ = (
        Index("ix_direct_messages_pair_created", "sender_id", "recipient_id", "created_at"),
    )

    sender_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class FloorPresence(Base):
    """Current gym-floor status, one row per member."""

    __tablename__ = "floor_presence"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="idle")
    current_exercise: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkoutReaction(UUIDMixin, Base):
    """One current reaction per member and workout log."""

    __tablename__ = "reactions"
    __table_args__ = (
        UniqueConstraint("target_type", "target_id", "user_id", name="uq_reactions_target_user"),
        Index("ix_reactions_target", "target_type", "target_id"),
    )

    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reaction_type: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class FloorBriefing(UUIDMixin, TimestampMixin, Base):
    """Generated squad coaching copy, scoped to a deterministic friend group."""

    __tablename__ = "floor_briefings"

    squad_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    briefing_text: Mapped[str] = mapped_column(Text, nullable=False)


class Block(UUIDMixin, TimestampMixin, Base):
    """Member block list."""

    __tablename__ = "blocks"
    __table_args__ = (
        UniqueConstraint("blocker_id", "blocked_id", name="uq_blocks_pair"),
    )

    blocker_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )


class Report(UUIDMixin, TimestampMixin, Base):
    """Abuse or safety report."""

    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_status_category", "status", "category"),)

    reporter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    reported_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    message_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("direct_messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    ai_chat_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_chats.id", ondelete="SET NULL"),
        nullable=True,
    )
    category: Mapped[ReportCategory] = mapped_column(
        SAEnum(
            ReportCategory,
            name="report_category",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=ReportCategory.OTHER,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(
            ReportStatus,
            name="report_status",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=ReportStatus.OPEN,
        nullable=False,
    )
    resolved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class Playlist(UUIDMixin, TimestampMixin, Base):
    """External music playlist link (no audio hosting)."""

    __tablename__ = "playlists"
    __table_args__ = (Index("ix_playlists_public_mood", "is_public", "mood_tag"),)

    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    platform: Mapped[MusicPlatform] = mapped_column(
        SAEnum(
            MusicPlatform,
            name="music_platform",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=MusicPlatform.SPOTIFY,
        nullable=False,
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    mood_tag: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
