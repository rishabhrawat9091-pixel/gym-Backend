"""Subscription and manual payment schemas."""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.subscription import PaymentMethod, PaymentStatus, SubscriptionStatus


class SubscriptionPlanCreate(BaseModel):
    """Admin request to create a subscription plan."""

    name: str = Field(min_length=2, max_length=120)
    duration_days: int = Field(gt=0, le=3650)
    price_cents: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=10)
    features: List[str] = Field(default_factory=list)


class SubscriptionPlanRead(BaseModel):
    """Public subscription plan representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    duration_days: int
    price_cents: int
    currency: str
    features: List[str]
    is_active: bool


class SubscriptionRead(BaseModel):
    """Member subscription status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    plan_id: uuid.UUID
    status: SubscriptionStatus
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    created_at: datetime


class RenewalRequest(BaseModel):
    """Member request to renew/subscribe via manual payment."""

    plan_id: uuid.UUID
    method: PaymentMethod = PaymentMethod.MANUAL_CASH
    reference: Optional[str] = Field(default=None, max_length=120)


class PaymentRead(BaseModel):
    """Manual payment record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subscription_id: uuid.UUID
    member_id: uuid.UUID
    amount_cents: int
    currency: str
    method: PaymentMethod
    reference: Optional[str] = None
    status: PaymentStatus
    recorded_by: Optional[uuid.UUID] = None
    created_at: datetime


class RenewalResponse(BaseModel):
    """Response when initiating a manual subscription renewal."""

    subscription: SubscriptionRead
    payment: PaymentRead


class PaymentApprovalRequest(BaseModel):
    """Admin decision on a pending manual payment."""

    approved: bool
    reference: Optional[str] = Field(default=None, max_length=120)
