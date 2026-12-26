"""Business logic for challenges, member chat, blocks, reports, and music playlists."""

import uuid
from typing import List, Optional, Tuple

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.social import ActivityEvent, ActivityType, Block, Challenge, DirectMessage, Friendship, FriendshipStatus, Participant, Playlist, Report
from app.models.user import User, UserRole
from app.repositories.social_repo import SocialRepository
from app.repositories.user_repo import UserRepository
from app.schemas.social import (
    ChallengeCreate,
    ChallengeJoinRequest,
    ChallengeProgressRequest,
    LeaderboardEntry,
    PlaylistCreate,
    ReportCreate,
)
from app.services.audit_service import AuditService


class SocialService:
    """Manages challenges, direct messaging moderation, and playlist links."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = SocialRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    async def create_challenge(
        self,
        creator_id: uuid.UUID,
        payload: ChallengeCreate,
        ip_address: Optional[str] = None,
    ) -> Challenge:
        challenge = await self.repo.create_challenge(
            creator_id=creator_id,
            title=payload.title,
            description=payload.description,
            metric=payload.metric,
            target_value=payload.target_value,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
        )
        await self.audit.log(
            action="challenge.create",
            resource_type="challenge",
            actor_id=creator_id,
            resource_id=str(challenge.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(challenge)
        return challenge

    async def list_challenges(
        self, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Challenge], int]:
        return await self.repo.list_challenges(limit=limit, offset=offset)

    async def join_challenge(
        self,
        challenge_id: uuid.UUID,
        member_id: uuid.UUID,
        payload: ChallengeJoinRequest,
    ) -> Participant:
        challenge = await self.repo.get_challenge(challenge_id)
        if challenge is None or not challenge.is_active:
            raise NotFoundError("Challenge not found or inactive")
        existing = await self.repo.get_participant(challenge_id, member_id)
        if existing is not None:
            raise ConflictError("Already joined this challenge")

        participant = await self.repo.create_participant(
            challenge_id=challenge_id,
            member_id=member_id,
            leaderboard_opt_in=payload.leaderboard_opt_in,
        )
        await self.db.commit()
        await self.db.refresh(participant)
        self.db.add(ActivityEvent(user_id=member_id, event_type=ActivityType.CHALLENGE_JOINED, metadata_json={"challenge_id": str(challenge_id), "title": challenge.title}))
        await self.db.commit()
        return participant

    async def log_challenge_progress(
        self,
        challenge_id: uuid.UUID,
        member_id: uuid.UUID,
        payload: ChallengeProgressRequest,
    ) -> Participant:
        participant = await self.repo.get_participant(challenge_id, member_id)
        if participant is None:
            raise NotFoundError("You have not joined this challenge")
        participant.progress_value += payload.delta
        challenge = await self.repo.get_challenge(challenge_id)
        self.db.add(ActivityEvent(user_id=member_id, event_type=ActivityType.CHALLENGE_PROGRESS, metadata_json={"challenge_id": str(challenge_id), "title": challenge.title if challenge else "Challenge", "delta": payload.delta, "progress": participant.progress_value}))
        await self.db.commit()
        await self.db.refresh(participant)
        return participant

    async def get_leaderboard(
        self, challenge_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[LeaderboardEntry], int]:
        challenge = await self.repo.get_challenge(challenge_id)
        if challenge is None:
            raise NotFoundError("Challenge not found")
        rows, total = await self.repo.list_leaderboard(challenge_id, limit=limit, offset=offset)
        entries = [
            LeaderboardEntry(
                rank=offset + idx + 1,
                member_id=participant.member_id,
                display_name=display_name or "Member",
                progress_value=participant.progress_value,
            )
            for idx, (participant, display_name) in enumerate(rows)
        ]
        return entries, total

    async def send_direct_message(
        self, sender_id: uuid.UUID, recipient_id: uuid.UUID, content: str
    ) -> DirectMessage:
        if sender_id == recipient_id:
            raise BadRequestError("Cannot send direct messages to yourself")
        recipient = await self.user_repo.get_by_id(recipient_id)
        if recipient is None or not recipient.is_active:
            raise NotFoundError("Recipient not found")
        friendship = (await self.db.execute(select(Friendship.id).where(
            Friendship.status == FriendshipStatus.ACCEPTED,
            or_(and_(Friendship.requester_id == sender_id, Friendship.addressee_id == recipient_id),
                and_(Friendship.addressee_id == sender_id, Friendship.requester_id == recipient_id)),
        ))).scalar_one_or_none()
        if friendship is None:
            raise ForbiddenError("Direct messages are available between accepted friends")
        if await self.repo.is_blocked_either_way(sender_id, recipient_id):
            raise ForbiddenError("Messaging is blocked between these users")

        msg = await self.repo.create_message(sender_id, recipient_id, content)
        await self.db.commit()
        await self.db.refresh(msg)
        return msg

    async def list_messages(
        self, user_id: uuid.UUID, peer_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> Tuple[List[DirectMessage], int]:
        return await self.repo.list_messages_between(user_id, peer_id, limit=limit, offset=offset)

    async def block_user(self, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> Block:
        if blocker_id == blocked_id:
            raise BadRequestError("Cannot block yourself")
        target = await self.user_repo.get_by_id(blocked_id)
        if target is None:
            raise NotFoundError("User not found")
        block = await self.repo.create_block(blocker_id, blocked_id)
        await self.audit.log(
            action="chat.block",
            resource_type="user",
            actor_id=blocker_id,
            resource_id=str(blocked_id),
        )
        await self.db.commit()
        return block

    async def unblock_user(self, blocker_id: uuid.UUID, blocked_id: uuid.UUID) -> None:
        await self.repo.delete_block(blocker_id, blocked_id)
        await self.db.commit()

    async def create_report(
        self, reporter_id: uuid.UUID, payload: ReportCreate, ip_address: Optional[str] = None
    ) -> Report:
        if payload.reported_user_id is None and payload.message_id is None:
            raise BadRequestError("Provide reported_user_id or message_id")
        report = await self.repo.create_report(
            reporter_id=reporter_id,
            reported_user_id=payload.reported_user_id,
            message_id=payload.message_id,
            category=payload.category,
            reason=payload.reason,
        )
        await self.audit.log(
            action="chat.report.create",
            resource_type="report",
            actor_id=reporter_id,
            resource_id=str(report.id),
            metadata={"category": payload.category.value},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(report)
        return report

    async def list_playlists(
        self, user_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Playlist], int]:
        return await self.repo.list_playlists(user_id, limit=limit, offset=offset)

    async def create_playlist(
        self, user_id: uuid.UUID, payload: PlaylistCreate
    ) -> Playlist:
        playlist = await self.repo.create_playlist(
            created_by=user_id,
            title=payload.title,
            platform=payload.platform,
            url=str(payload.url),
            mood_tag=payload.mood_tag,
            is_public=payload.is_public,
        )
        await self.db.commit()
        await self.db.refresh(playlist)
        return playlist

    async def delete_playlist(self, playlist_id: uuid.UUID, user: User) -> None:
        playlist = await self.repo.get_playlist(playlist_id)
        if playlist is None:
            raise NotFoundError("Playlist not found")
        if playlist.created_by != user.id and user.role != UserRole.ADMIN:
            raise ForbiddenError("Not authorized to delete this playlist")
        await self.repo.delete_playlist(playlist)
        await self.db.commit()
