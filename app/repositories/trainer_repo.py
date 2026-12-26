"""Trainer and member assignment repository."""

import uuid
from typing import List, Optional, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models.trainer import AssignedBy, Assignment, Trainer


class TrainerRepository:
    """Data access layer for AI trainers and assignments."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_active_trainers(self) -> List[Trainer]:
        stmt = (
            select(Trainer)
            .where(Trainer.is_active.is_(True))
            .order_by(Trainer.created_at.asc(), Trainer.slug.asc())
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_trainer(self, trainer_id: uuid.UUID) -> Optional[Trainer]:
        stmt = select(Trainer).where(Trainer.id == trainer_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Optional[Trainer]:
        stmt = select(Trainer).where(Trainer.slug == slug)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_trainer(
        self, slug: str, name: str, specialty: str, persona_prompt: str
    ) -> Trainer:
        trainer = Trainer(
            slug=slug,
            name=name,
            specialty=specialty,
            persona_prompt=persona_prompt,
        )
        self.db.add(trainer)
        await self.db.flush()
        return trainer

    async def get_active_assignment(self, member_id: uuid.UUID) -> Optional[Assignment]:
        stmt = (
            select(Assignment)
            .options(joinedload(Assignment.trainer))
            .where(Assignment.member_id == member_id, Assignment.is_active.is_(True))
            .order_by(Assignment.assigned_at.desc())
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_trainer_loads(self) -> List[Tuple[Trainer, int]]:
        stmt = (
            select(Trainer, func.count(Assignment.id))
            .outerjoin(
                Assignment,
                (Assignment.trainer_id == Trainer.id) & (Assignment.is_active.is_(True)),
            )
            .where(Trainer.is_active.is_(True))
            .group_by(Trainer.id)
            .order_by(func.count(Assignment.id).asc(), Trainer.slug.asc())
        )
        rows = (await self.db.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def deactivate_member_assignments(self, member_id: uuid.UUID) -> None:
        stmt = (
            update(Assignment)
            .where(Assignment.member_id == member_id, Assignment.is_active.is_(True))
            .values(is_active=False)
        )
        await self.db.execute(stmt)

    async def create_assignment(
        self,
        member_id: uuid.UUID,
        trainer_id: uuid.UUID,
        assigned_by: AssignedBy,
    ) -> Assignment:
        assignment = Assignment(
            member_id=member_id,
            trainer_id=trainer_id,
            assigned_by=assigned_by,
            is_active=True,
        )
        self.db.add(assignment)
        await self.db.flush()
        return await self.get_active_assignment(member_id)  # type: ignore[return-value]
