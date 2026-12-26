"""Subscription and manual payment repository."""

import uuid
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import (
    Payment,
    PaymentMethod,
    PaymentStatus,
    Subscription,
    SubscriptionPlan,
    SubscriptionStatus,
)


class SubscriptionRepository:
    """Data access layer for plans, subscriptions, and payments."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_plans(
        self, active_only: bool = True, limit: int = 20, offset: int = 0
    ) -> Tuple[List[SubscriptionPlan], int]:
        stmt = select(SubscriptionPlan)
        count_stmt = select(func.count(SubscriptionPlan.id))
        if active_only:
            stmt = stmt.where(SubscriptionPlan.is_active.is_(True))
            count_stmt = count_stmt.where(SubscriptionPlan.is_active.is_(True))
        stmt = stmt.order_by(SubscriptionPlan.price_cents.asc()).limit(limit).offset(offset)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def get_plan(self, plan_id: uuid.UUID) -> Optional[SubscriptionPlan]:
        stmt = select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_plan_by_name(self, name: str) -> Optional[SubscriptionPlan]:
        stmt = select(SubscriptionPlan).where(SubscriptionPlan.name == name)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_plan(
        self,
        name: str,
        duration_days: int,
        price_cents: int,
        currency: str,
        features: List[str],
    ) -> SubscriptionPlan:
        plan = SubscriptionPlan(
            name=name,
            duration_days=duration_days,
            price_cents=price_cents,
            currency=currency,
            features=features,
        )
        self.db.add(plan)
        await self.db.flush()
        return plan

    async def get_latest_subscription(self, member_id: uuid.UUID) -> Optional[Subscription]:
        stmt = (
            select(Subscription)
            .where(Subscription.member_id == member_id)
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_subscription(self, subscription_id: uuid.UUID) -> Optional[Subscription]:
        stmt = select(Subscription).where(Subscription.id == subscription_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_subscription(
        self,
        member_id: uuid.UUID,
        plan_id: uuid.UUID,
        status: SubscriptionStatus = SubscriptionStatus.PENDING,
        starts_at: Optional[datetime] = None,
        ends_at: Optional[datetime] = None,
    ) -> Subscription:
        sub = Subscription(
            member_id=member_id,
            plan_id=plan_id,
            status=status,
            starts_at=starts_at,
            ends_at=ends_at,
        )
        self.db.add(sub)
        await self.db.flush()
        return sub

    async def create_payment(
        self,
        subscription_id: uuid.UUID,
        member_id: uuid.UUID,
        amount_cents: int,
        currency: str,
        method: PaymentMethod,
        reference: Optional[str] = None,
        status: PaymentStatus = PaymentStatus.PENDING,
    ) -> Payment:
        payment = Payment(
            subscription_id=subscription_id,
            member_id=member_id,
            amount_cents=amount_cents,
            currency=currency,
            method=method,
            reference=reference,
            status=status,
        )
        self.db.add(payment)
        await self.db.flush()
        return payment

    async def get_payment(self, payment_id: uuid.UUID) -> Optional[Payment]:
        stmt = select(Payment).where(Payment.id == payment_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()
