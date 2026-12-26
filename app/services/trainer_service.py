"""AI trainer persona management, balanced auto-assignment, and admin reassignment."""

import uuid
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.trainer import AssignedBy, Assignment, Trainer
from app.repositories.trainer_repo import TrainerRepository
from app.repositories.user_repo import UserRepository
from app.services.audit_service import AuditService

DEFAULT_TRAINERS = [
    {
        "slug": "titan",
        "name": "Coach Titan",
        "specialty": "Strength & Hypertrophy",
        "persona_prompt": (
            "You are Coach Titan, a disciplined, encouraging strength and hypertrophy coach. "
            "Focus on progressive overload, compound movements, and solid recovery."
        ),
    },
    {
        "slug": "nova",
        "name": "Coach Nova",
        "specialty": "Conditioning, Mobility & Endurance",
        "persona_prompt": (
            "You are Coach Nova, an energetic conditioning and mobility specialist. "
            "Focus on sustainable cardio, joint-friendly movement, and consistent habits."
        ),
    },
    {
        "slug": "zen",
        "name": "Coach Zen",
        "specialty": "Foundations, Flexibility & Recovery",
        "persona_prompt": (
            "You are Coach Zen, a calm, supportive coach focused on beginner foundations, "
            "form mastery, flexibility, and stress-aware recovery."
        ),
    },
]


class TrainerService:
    """Handles AI trainer personas and member assignments."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = TrainerRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    async def ensure_default_trainers(self) -> List[Trainer]:
        """Ensure the 3 default AI trainer personas exist."""
        trainers = await self.repo.list_active_trainers()
        if trainers:
            return trainers
        created: List[Trainer] = []
        for item in DEFAULT_TRAINERS:
            existing = await self.repo.get_by_slug(item["slug"])
            if existing is None:
                trainer = await self.repo.create_trainer(
                    slug=item["slug"],
                    name=item["name"],
                    specialty=item["specialty"],
                    persona_prompt=item["persona_prompt"],
                )
                created.append(trainer)
            else:
                created.append(existing)
        await self.db.commit()
        return await self.repo.list_active_trainers()

    async def list_trainers(self) -> List[Trainer]:
        return await self.ensure_default_trainers()

    async def get_or_assign_trainer(self, member_id: uuid.UUID) -> Assignment:
        await self.ensure_default_trainers()
        assignment = await self.repo.get_active_assignment(member_id)
        if assignment is not None:
            return assignment

        loads = await self.repo.get_trainer_loads()
        if not loads:
            raise NotFoundError("No active AI trainers available")

        # Balanced auto-assignment: pick trainer with fewest active members
        target_trainer, _ = loads[0]
        assignment = await self.repo.create_assignment(
            member_id=member_id,
            trainer_id=target_trainer.id,
            assigned_by=AssignedBy.AUTO,
        )
        await self.audit.log(
            action="trainer.auto_assign",
            resource_type="assignment",
            actor_id=member_id,
            resource_id=str(assignment.id),
            metadata={"trainer_slug": target_trainer.slug},
        )
        await self.db.commit()
        return assignment

    async def reassign_member(
        self,
        member_id: uuid.UUID,
        trainer_id: uuid.UUID,
        admin_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> Assignment:
        member = await self.user_repo.get_by_id(member_id)
        if member is None:
            raise NotFoundError("Member not found")
        trainer = await self.repo.get_trainer(trainer_id)
        if trainer is None or not trainer.is_active:
            raise NotFoundError("Trainer not found or inactive")

        await self.repo.deactivate_member_assignments(member_id)
        assignment = await self.repo.create_assignment(
            member_id=member_id,
            trainer_id=trainer.id,
            assigned_by=AssignedBy.ADMIN,
        )
        await self.audit.log(
            action="trainer.admin_reassign",
            resource_type="assignment",
            actor_id=admin_id,
            resource_id=str(assignment.id),
            metadata={"member_id": str(member_id), "trainer_slug": trainer.slug},
            ip_address=ip_address,
        )
        await self.db.commit()
        return assignment
