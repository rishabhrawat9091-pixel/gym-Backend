"""Repository for challenges, chat, blocks, reports, and playlists."""

import uuid
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.member import MemberProfile
from app.models.social import (
    Block,
    Challenge,
    ChallengeMetric,
    DirectMessage,
    MusicPlatform,
    Participant,
    Playlist,
    Report,
    ReportCategory,
)


class SocialRepository:
    """Data access layer for challenges, direct chat, moderation, and playlists."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_challenge(
        self,
        creator_id: uuid.UUID,
        title: str,
        description: Optional[str],
        metric: ChallengeMetric,
        target_value: int,
        starts_at: datetime,
        ends_at: datetime,
    ) -> Challenge:
        challenge = Challenge(
            creator_id=creator_id,
            title=title,
            description=description,
            metric=metric,
            target_value=target_value,
            starts_at=starts_at,
            ends_at=ends_at,
        )
        self.db.add(challenge)
        await self.db.flush()
        return challenge

    async def get_challenge(self, challenge_id: uuid.UUID) -> Optional[Challenge]:
        stmt = select(Challenge).where(Challenge.id == challenge_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_challenges(
        self, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Challenge], int]:
        stmt = (
            select(Challenge)
            .where(Challenge.is_active.is_(True))
            .order_by(Challenge.ends_at.asc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(Challenge.id)).where(Challenge.is_active.is_(True))
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def get_participant(
        self, challenge_id: uuid.UUID, member_id: uuid.UUID
    ) -> Optional[Participant]:
        stmt = select(Participant).where(
            Participant.challenge_id == challenge_id,
            Participant.member_id == member_id,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_participant(
        self, challenge_id: uuid.UUID, member_id: uuid.UUID, leaderboard_opt_in: bool
    ) -> Participant:
        participant = Participant(
            challenge_id=challenge_id,
            member_id=member_id,
            leaderboard_opt_in=leaderboard_opt_in,
        )
        self.db.add(participant)
        await self.db.flush()
        return participant

    async def list_leaderboard(
        self, challenge_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Tuple[Participant, Optional[str]]], int]:
        stmt = (
            select(Participant, MemberProfile.display_name)
            .outerjoin(MemberProfile, MemberProfile.user_id == Participant.member_id)
            .where(
                Participant.challenge_id == challenge_id,
                Participant.leaderboard_opt_in.is_(True),
            )
            .order_by(Participant.progress_value.desc(), Participant.joined_at.asc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(Participant.id)).where(
            Participant.challenge_id == challenge_id,
            Participant.leaderboard_opt_in.is_(True),
        )
        rows = [(r[0], r[1]) for r in (await self.db.execute(stmt)).all()]
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return rows, total

    async def is_blocked_either_way(
        self, user_a: uuid.UUID, user_b: uuid.UUID
    ) -> bool:
        stmt = select(Block.id).where(
            or_(
                and_(Block.blocker_id == user_a, Block.blocked_id == user_b),
                and_(Block.blocker_id == user_b, Block.blocked_id == user_a),
            )
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def create_block(self, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> Block:
        existing = (
            await self.db.execute(
                select(Block).where(
                    Block.blocker_id == blocker_id, Block.blocked_id == blocked_id
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        block = Block(blocker_id=blocker_id, blocked_id=blocked_id)
        self.db.add(block)
        await self.db.flush()
        return block

    async def delete_block(self, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
        await self.db.execute(
            delete(Block).where(
                Block.blocker_id == blocker_id, Block.blocked_id == blocked_id
            )
        )

    async def create_message(
        self, sender_id: uuid.UUID, recipient_id: uuid.UUID, content: str
    ) -> DirectMessage:
        msg = DirectMessage(
            sender_id=sender_id,
            recipient_id=recipient_id,
            content=content,
        )
        self.db.add(msg)
        await self.db.flush()
        return msg

    async def list_messages_between(
        self, user_a: uuid.UUID, user_b: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> Tuple[List[DirectMessage], int]:
        pair_filter = or_(
            and_(DirectMessage.sender_id == user_a, DirectMessage.recipient_id == user_b),
            and_(DirectMessage.sender_id == user_b, DirectMessage.recipient_id == user_a),
        )
        stmt = (
            select(DirectMessage)
            .where(pair_filter)
            .order_by(DirectMessage.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(DirectMessage.id)).where(pair_filter)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def create_report(
        self,
        reporter_id: uuid.UUID,
        reported_user_id: Optional[uuid.UUID],
        message_id: Optional[uuid.UUID],
        category: ReportCategory,
        reason: str,
    ) -> Report:
        report = Report(
            reporter_id=reporter_id,
            reported_user_id=reported_user_id,
            message_id=message_id,
            category=category,
            reason=reason,
        )
        self.db.add(report)
        await self.db.flush()
        return report

    async def create_playlist(
        self,
        created_by: uuid.UUID,
        title: str,
        platform: MusicPlatform,
        url: str,
        mood_tag: Optional[str],
        is_public: bool,
    ) -> Playlist:
        playlist = Playlist(
            created_by=created_by,
            title=title,
            platform=platform,
            url=url,
            mood_tag=mood_tag,
            is_public=is_public,
        )
        self.db.add(playlist)
        await self.db.flush()
        return playlist

    async def get_playlist(self, playlist_id: uuid.UUID) -> Optional[Playlist]:
        stmt = select(Playlist).where(Playlist.id == playlist_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_playlists(
        self, user_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Playlist], int]:
        vis = or_(Playlist.is_public.is_(True), Playlist.created_by == user_id)
        stmt = (
            select(Playlist)
            .where(vis)
            .order_by(Playlist.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(Playlist.id)).where(vis)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def delete_playlist(self, playlist: Playlist) -> None:
        await self.db.delete(playlist)
        await self.db.flush()
