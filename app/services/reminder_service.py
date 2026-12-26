"""Reminder scheduling and delivery service."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.reminder import Reminder, ReminderChannel, ReminderType
from app.models.subscription import Subscription, SubscriptionStatus
from app.repositories.reminder_repo import ReminderRepository
from app.schemas.reminder import ReminderCreate
from app.services.notification_service import get_notification_sender


class ReminderService:
    """Manages workout and subscription expiry reminders."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ReminderRepository(db)

    async def list_my_reminders(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Reminder], int]:
        return await self.repo.list_for_member(member_id, limit=limit, offset=offset)

    async def create_workout_reminder(
        self, member_id: uuid.UUID, payload: ReminderCreate
    ) -> Reminder:
        now = datetime.now(timezone.utc)
        reminder = await self.repo.create(
            member_id=member_id,
            reminder_type=ReminderType.WORKOUT,
            channel=payload.channel,
            title=payload.title,
            body=payload.body,
            scheduled_for=payload.scheduled_for,
            sent_at=now if payload.scheduled_for <= now else None,
        )
        sender = get_notification_sender(payload.channel)
        await sender.send(member_id, payload.title, payload.body)
        await self.db.commit()
        await self.db.refresh(reminder)
        return reminder

    async def mark_read(self, reminder_id: uuid.UUID, member_id: uuid.UUID) -> Reminder:
        reminder = await self.repo.get_by_id(reminder_id)
        if reminder is None:
            raise NotFoundError("Reminder not found")
        if reminder.member_id != member_id:
            raise ForbiddenError("Cannot modify another member's reminder")
        reminder.read_at = datetime.now(timezone.utc)
        await self.db.commit()
        await self.db.refresh(reminder)
        return reminder

    async def generate_expiry_reminders(self, days_ahead: int = 3) -> int:
        """Create in-app reminders for subscriptions expiring within days_ahead."""
        now = datetime.now(timezone.utc)
        horizon = now + timedelta(days=days_ahead)
        stmt = select(Subscription).where(
            Subscription.status == SubscriptionStatus.ACTIVE,
            Subscription.ends_at.is_not(None),
            Subscription.ends_at <= horizon,
            Subscription.ends_at > now,
        )
        expiring = list((await self.db.execute(stmt)).scalars().all())
        count = 0
        for sub in expiring:
            await self.repo.create(
                member_id=sub.member_id,
                reminder_type=ReminderType.SUBSCRIPTION_EXPIRY,
                channel=ReminderChannel.IN_APP,
                title="Subscription Expiring Soon",
                body="Your gym membership expires within 3 days. Renew to keep your streak going!",
                scheduled_for=now,
                sent_at=now,
            )
            count += 1
        if count > 0:
            await self.db.commit()
        return count
