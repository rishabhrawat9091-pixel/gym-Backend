"""Reminder repository."""

import uuid
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reminder import Reminder, ReminderChannel, ReminderType


class ReminderRepository:
    """Data access layer for member reminders."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(
        self,
        member_id: uuid.UUID,
        reminder_type: ReminderType,
        channel: ReminderChannel,
        title: str,
        body: str,
        scheduled_for: datetime,
        sent_at: Optional[datetime] = None,
    ) -> Reminder:
        reminder = Reminder(
            member_id=member_id,
            reminder_type=reminder_type,
            channel=channel,
            title=title,
            body=body,
            scheduled_for=scheduled_for,
            sent_at=sent_at,
        )
        self.db.add(reminder)
        await self.db.flush()
        return reminder

    async def get_by_id(self, reminder_id: uuid.UUID) -> Optional[Reminder]:
        stmt = select(Reminder).where(Reminder.id == reminder_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_for_member(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Reminder], int]:
        stmt = (
            select(Reminder)
            .where(Reminder.member_id == member_id)
            .order_by(Reminder.scheduled_for.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(Reminder.id)).where(Reminder.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total
