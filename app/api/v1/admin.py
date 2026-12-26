"""Admin and Boss Bot dashboard endpoints."""

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.admin import (
    AttendanceMetricsRead,
    BossBotSummaryResponse,
    ExpiringSubscriptionRead,
    InactiveMemberRead,
    SafetyCasesResponse,
    TrainerLoadRead,
)
from app.services.admin_service import AdminService
from app.services.llm import LLMProvider, get_llm_provider

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard/attendance", response_model=AttendanceMetricsRead)
async def dashboard_attendance(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AttendanceMetricsRead:
    """Get daily and weekly gym attendance metrics (admin only)."""
    return await AdminService(db).get_attendance_metrics()


@router.get("/dashboard/inactive-members", response_model=List[InactiveMemberRead])
async def dashboard_inactive_members(
    days: int = Query(default=14, ge=1, le=365),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> List[InactiveMemberRead]:
    """List active members with no recent check-ins or workout logs (admin only)."""
    return await AdminService(db).get_inactive_members(days=days)


@router.get("/dashboard/expiring-subscriptions", response_model=List[ExpiringSubscriptionRead])
async def dashboard_expiring_subscriptions(
    days: int = Query(default=7, ge=1, le=90),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> List[ExpiringSubscriptionRead]:
    """List active subscriptions expiring within N days (admin only)."""
    return await AdminService(db).get_expiring_subscriptions(days=days)


@router.get("/dashboard/trainer-load", response_model=List[TrainerLoadRead])
async def dashboard_trainer_load(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> List[TrainerLoadRead]:
    """Get member count and AI message volume per trainer (admin only)."""
    return await AdminService(db).get_trainer_load()


@router.get("/dashboard/safety-cases", response_model=SafetyCasesResponse)
async def dashboard_safety_cases(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> SafetyCasesResponse:
    """List flagged AI safety cases and open moderation reports (admin only)."""
    return await AdminService(db).get_safety_cases()


@router.post("/boss-bot/summary", response_model=BossBotSummaryResponse)
async def boss_bot_daily_summary(
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> BossBotSummaryResponse:
    """Generate Boss Bot's daily AI operational summary (admin only)."""
    return await AdminService(db).generate_boss_bot_summary(llm=llm, admin_id=admin_user.id)
