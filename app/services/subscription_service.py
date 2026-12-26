"""Subscription and manual payment business logic."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.subscription import (
    Payment,
    PaymentStatus,
    Subscription,
    SubscriptionPlan,
    SubscriptionStatus,
)
from app.repositories.subscription_repo import SubscriptionRepository
from app.schemas.subscription import (
    PaymentApprovalRequest,
    RenewalRequest,
    SubscriptionPlanCreate,
)
from app.services.audit_service import AuditService


class SubscriptionService:
    """Manages subscription plans, member renewals, and manual payment approvals."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = SubscriptionRepository(db)
        self.audit = AuditService(db)

    async def list_plans(
        self, limit: int = 20, offset: int = 0
    ) -> Tuple[List[SubscriptionPlan], int]:
        return await self.repo.list_plans(active_only=True, limit=limit, offset=offset)

    async def create_plan(
        self,
        payload: SubscriptionPlanCreate,
        admin_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> SubscriptionPlan:
        existing = await self.repo.get_plan_by_name(payload.name)
        if existing is not None:
            raise ConflictError("Subscription plan with this name already exists")
        plan = await self.repo.create_plan(
            name=payload.name,
            duration_days=payload.duration_days,
            price_cents=payload.price_cents,
            currency=payload.currency,
            features=payload.features,
        )
        await self.audit.log(
            action="subscription_plan.create",
            resource_type="subscription_plan",
            actor_id=admin_id,
            resource_id=str(plan.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(plan)
        return plan

    async def get_my_subscription(self, member_id: uuid.UUID) -> Subscription:
        sub = await self.repo.get_latest_subscription(member_id)
        if sub is None:
            raise NotFoundError("No subscription found for member")
        if (
            sub.status == SubscriptionStatus.ACTIVE
            and sub.ends_at is not None
        ):
            ends_at = sub.ends_at
            if ends_at.tzinfo is None:
                ends_at = ends_at.replace(tzinfo=timezone.utc)
            if ends_at <= datetime.now(timezone.utc):
                sub.status = SubscriptionStatus.EXPIRED
                await self.db.commit()
                await self.db.refresh(sub)
        return sub

    async def request_renewal(
        self,
        member_id: uuid.UUID,
        payload: RenewalRequest,
        ip_address: Optional[str] = None,
    ) -> Tuple[Subscription, Payment]:
        plan = await self.repo.get_plan(payload.plan_id)
        if plan is None or not plan.is_active:
            raise NotFoundError("Subscription plan not found or inactive")

        sub = await self.repo.create_subscription(
            member_id=member_id,
            plan_id=plan.id,
            status=SubscriptionStatus.PENDING,
        )
        payment = await self.repo.create_payment(
            subscription_id=sub.id,
            member_id=member_id,
            amount_cents=plan.price_cents,
            currency=plan.currency,
            method=payload.method,
            reference=payload.reference,
            status=PaymentStatus.PENDING,
        )
        await self.audit.log(
            action="subscription.renewal.request",
            resource_type="payment",
            actor_id=member_id,
            resource_id=str(payment.id),
            metadata={"plan_id": str(plan.id), "method": payload.method.value},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(sub)
        await self.db.refresh(payment)
        return sub, payment

    async def approve_payment(
        self,
        payment_id: uuid.UUID,
        payload: PaymentApprovalRequest,
        admin_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> Tuple[Payment, Subscription]:
        payment = await self.repo.get_payment(payment_id)
        if payment is None:
            raise NotFoundError("Payment not found")
        if payment.status != PaymentStatus.PENDING:
            raise BadRequestError("Payment has already been processed")

        sub = await self.repo.get_subscription(payment.subscription_id)
        if sub is None:
            raise NotFoundError("Associated subscription not found")
        plan = await self.repo.get_plan(sub.plan_id)
        if plan is None:
            raise NotFoundError("Associated plan not found")

        payment.recorded_by = admin_id
        if payload.reference:
            payment.reference = payload.reference

        now = datetime.now(timezone.utc)
        if payload.approved:
            payment.status = PaymentStatus.APPROVED
            sub.status = SubscriptionStatus.ACTIVE
            sub.starts_at = now
            sub.ends_at = now + timedelta(days=plan.duration_days)
        else:
            payment.status = PaymentStatus.REJECTED
            sub.status = SubscriptionStatus.CANCELLED

        await self.audit.log(
            action="subscription.payment.decision",
            resource_type="payment",
            actor_id=admin_id,
            resource_id=str(payment.id),
            metadata={"approved": payload.approved, "subscription_id": str(sub.id)},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(payment)
        await self.db.refresh(sub)
        return payment, sub
