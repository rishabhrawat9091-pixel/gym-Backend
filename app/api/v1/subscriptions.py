"""Subscription plans, renewal, and manual payment approval endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user, require_admin
from app.core.cache import cache
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.subscription import (
    PaymentApprovalRequest,
    PaymentRead,
    RenewalRequest,
    RenewalResponse,
    SubscriptionPlanCreate,
    SubscriptionPlanRead,
    SubscriptionRead,
)
from app.services.subscription_service import SubscriptionService

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("/plans", response_model=PaginatedResponse[SubscriptionPlanRead])
async def list_plans(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[SubscriptionPlanRead]:
    """List active gym subscription plans (Redis-cached)."""
    cache_key = f"subscriptions:plans:{limit}:{offset}"
    cached = await cache.get_json(cache_key)
    if cached is not None:
        return PaginatedResponse[SubscriptionPlanRead].model_validate(cached)
    items, total = await SubscriptionService(db).list_plans(limit=limit, offset=offset)
    response = PaginatedResponse(
        items=[SubscriptionPlanRead.model_validate(p) for p in items],
        total=total,
        limit=limit,
        offset=offset,
    )
    await cache.set_json(cache_key, response.model_dump(mode="json"))
    return response


@router.post(
    "/plans",
    response_model=SubscriptionPlanRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_plan(
    payload: SubscriptionPlanCreate,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> SubscriptionPlanRead:
    """Create a new subscription plan (admin only)."""
    plan = await SubscriptionService(db).create_plan(
        payload, admin_id=admin_user.id, ip_address=get_client_ip(request)
    )
    await cache.delete_prefix("subscriptions:plans:")
    return SubscriptionPlanRead.model_validate(plan)


@router.get("/me", response_model=SubscriptionRead)
async def get_my_subscription(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubscriptionRead:
    """Get the authenticated member's current subscription status."""
    sub = await SubscriptionService(db).get_my_subscription(current_user.id)
    return SubscriptionRead.model_validate(sub)


@router.post(
    "/renew",
    response_model=RenewalResponse,
    status_code=status.HTTP_201_CREATED,
)
async def renew_subscription(
    payload: RenewalRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RenewalResponse:
    """Initiate a subscription renewal with a manual payment."""
    sub, payment = await SubscriptionService(db).request_renewal(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return RenewalResponse(
        subscription=SubscriptionRead.model_validate(sub),
        payment=PaymentRead.model_validate(payment),
    )


@router.post("/payments/{payment_id}/approve", response_model=RenewalResponse)
async def approve_payment(
    payment_id: uuid.UUID,
    payload: PaymentApprovalRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RenewalResponse:
    """Approve or reject a pending manual payment (admin only)."""
    payment, sub = await SubscriptionService(db).approve_payment(
        payment_id,
        payload,
        admin_id=admin_user.id,
        ip_address=get_client_ip(request),
    )
    return RenewalResponse(
        subscription=SubscriptionRead.model_validate(sub),
        payment=PaymentRead.model_validate(payment),
    )
