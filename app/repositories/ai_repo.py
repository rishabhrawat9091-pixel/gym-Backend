"""AI chat, plans, and token usage repository."""

import uuid
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai import AIChat, AIUsage, ChatRole, DietPlan, WorkoutPlan


class AIRepository:
    """Data access layer for AI chats, generated plans, and daily token usage."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def add_chat_message(
        self,
        member_id: uuid.UUID,
        trainer_id: uuid.UUID,
        role: ChatRole,
        content: str,
        safety_flagged: bool = False,
        safety_reason: Optional[str] = None,
    ) -> AIChat:
        msg = AIChat(
            member_id=member_id,
            trainer_id=trainer_id,
            role=role,
            content=content,
            safety_flagged=safety_flagged,
            safety_reason=safety_reason,
        )
        self.db.add(msg)
        await self.db.flush()
        return msg

    async def list_chat_history(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[AIChat], int]:
        stmt = (
            select(AIChat)
            .where(AIChat.member_id == member_id)
            .order_by(AIChat.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(AIChat.id)).where(AIChat.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def get_recent_chat(self, member_id: uuid.UUID, limit: int = 8) -> List[AIChat]:
        stmt = (
            select(AIChat)
            .where(AIChat.member_id == member_id)
            .order_by(AIChat.created_at.desc())
            .limit(limit)
        )
        items = list((await self.db.execute(stmt)).scalars().all())
        items.reverse()
        return items

    async def get_usage(self, member_id: uuid.UUID, usage_date: date) -> Optional[AIUsage]:
        stmt = select(AIUsage).where(
            AIUsage.member_id == member_id, AIUsage.usage_date == usage_date
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def record_usage(
        self,
        member_id: uuid.UUID,
        usage_date: date,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> AIUsage:
        usage = await self.get_usage(member_id, usage_date)
        total = prompt_tokens + completion_tokens
        if usage is None:
            usage = AIUsage(
                member_id=member_id,
                usage_date=usage_date,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total,
                requests_count=1,
            )
            self.db.add(usage)
        else:
            usage.prompt_tokens += prompt_tokens
            usage.completion_tokens += completion_tokens
            usage.total_tokens += total
            usage.requests_count += 1
        await self.db.flush()
        return usage

    async def save_workout_plan(
        self,
        member_id: uuid.UUID,
        trainer_id: uuid.UUID,
        title: str,
        plan_json: Dict[str, Any],
        planned_days: List[int],
    ) -> WorkoutPlan:
        await self.db.execute(
            update(WorkoutPlan)
            .where(WorkoutPlan.member_id == member_id, WorkoutPlan.is_active.is_(True))
            .values(is_active=False)
        )
        plan = WorkoutPlan(
            member_id=member_id,
            trainer_id=trainer_id,
            title=title,
            plan_json=plan_json,
            planned_days=planned_days,
            is_active=True,
        )
        self.db.add(plan)
        await self.db.flush()
        return plan

    async def list_workout_plans(
        self, member_id: uuid.UUID, limit: int = 10, offset: int = 0
    ) -> Tuple[List[WorkoutPlan], int]:
        stmt = (
            select(WorkoutPlan)
            .where(WorkoutPlan.member_id == member_id)
            .order_by(WorkoutPlan.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(WorkoutPlan.id)).where(WorkoutPlan.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def save_diet_plan(
        self,
        member_id: uuid.UUID,
        trainer_id: uuid.UUID,
        title: str,
        daily_calories: Optional[int],
        plan_json: Dict[str, Any],
    ) -> DietPlan:
        await self.db.execute(
            update(DietPlan)
            .where(DietPlan.member_id == member_id, DietPlan.is_active.is_(True))
            .values(is_active=False)
        )
        plan = DietPlan(
            member_id=member_id,
            trainer_id=trainer_id,
            title=title,
            daily_calories=daily_calories,
            plan_json=plan_json,
            is_active=True,
        )
        self.db.add(plan)
        await self.db.flush()
        return plan

    async def list_diet_plans(
        self, member_id: uuid.UUID, limit: int = 10, offset: int = 0
    ) -> Tuple[List[DietPlan], int]:
        stmt = (
            select(DietPlan)
            .where(DietPlan.member_id == member_id)
            .order_by(DietPlan.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(DietPlan.id)).where(DietPlan.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total
