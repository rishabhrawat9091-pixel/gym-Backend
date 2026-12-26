"""Boss Bot and Admin dashboard service."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import List

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai import AIChat
from app.models.fitness import Attendance, WorkoutLog
from app.models.member import MemberProfile
from app.models.social import Report, ReportStatus
from app.models.subscription import Subscription, SubscriptionPlan, SubscriptionStatus
from app.models.trainer import Assignment, Trainer
from app.models.user import User, UserRole
from app.schemas.admin import (
    AttendanceMetricsRead,
    BossBotSummaryResponse,
    ExpiringSubscriptionRead,
    FlaggedSafetyCaseRead,
    InactiveMemberRead,
    SafetyCasesResponse,
    TrainerLoadRead,
)
from app.services.audit_service import AuditService
from app.services.llm import LLMProvider
from app.services.trainer_service import TrainerService


class AdminService:
    """Provides gym-wide operational insights and Boss Bot AI summaries."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.audit = AuditService(db)

    async def get_attendance_metrics(self) -> AttendanceMetricsRead:
        now = datetime.now(timezone.utc)
        today = now.date()
        seven_days_ago = today - timedelta(days=7)

        checkins_today = int(
            (
                await self.db.execute(
                    select(func.count(Attendance.id)).where(Attendance.local_date == today)
                )
            ).scalar_one()
        )
        checkins_7d = int(
            (
                await self.db.execute(
                    select(func.count(Attendance.id)).where(
                        Attendance.local_date >= seven_days_ago
                    )
                )
            ).scalar_one()
        )
        active_members = int(
            (
                await self.db.execute(
                    select(func.count(User.id)).where(
                        User.role == UserRole.MEMBER,
                        User.is_active.is_(True),
                        User.deleted_at.is_(None),
                    )
                )
            ).scalar_one()
        )
        return AttendanceMetricsRead(
            checkins_today_utc=checkins_today,
            checkins_last_7_days=checkins_7d,
            active_members=active_members,
        )

    async def get_inactive_members(self, days: int = 14) -> List[InactiveMemberRead]:
        cutoff_date = datetime.now(timezone.utc).date() - timedelta(days=days)
        members_stmt = (
            select(User, MemberProfile.display_name)
            .outerjoin(MemberProfile, MemberProfile.user_id == User.id)
            .where(
                User.role == UserRole.MEMBER,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
        members = (await self.db.execute(members_stmt)).all()

        inactive: List[InactiveMemberRead] = []
        for user, display_name in members:
            last_att = (
                await self.db.execute(
                    select(func.max(Attendance.local_date)).where(
                        Attendance.member_id == user.id
                    )
                )
            ).scalar_one_or_none()
            last_log = (
                await self.db.execute(
                    select(func.max(WorkoutLog.logged_date)).where(
                        WorkoutLog.member_id == user.id
                    )
                )
            ).scalar_one_or_none()

            latest = max([d for d in (last_att, last_log) if d is not None], default=None)
            if latest is None or latest < cutoff_date:
                last_dt = (
                    datetime.combine(latest, datetime.min.time(), tzinfo=timezone.utc)
                    if latest
                    else None
                )
                inactive.append(
                    InactiveMemberRead(
                        member_id=user.id,
                        display_name=display_name or "Member",
                        last_activity_at=last_dt,
                    )
                )
        return inactive

    async def get_expiring_subscriptions(
        self, days: int = 7
    ) -> List[ExpiringSubscriptionRead]:
        now = datetime.now(timezone.utc)
        horizon = now + timedelta(days=days)
        stmt = (
            select(Subscription, SubscriptionPlan.name)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(
                Subscription.status == SubscriptionStatus.ACTIVE,
                Subscription.ends_at.is_not(None),
                Subscription.ends_at <= horizon,
                Subscription.ends_at > now,
            )
            .order_by(Subscription.ends_at.asc())
        )
        rows = (await self.db.execute(stmt)).all()
        return [
            ExpiringSubscriptionRead(
                subscription_id=sub.id,
                member_id=sub.member_id,
                plan_name=plan_name,
                ends_at=sub.ends_at,  # type: ignore[arg-type]
            )
            for sub, plan_name in rows
        ]

    async def get_trainer_load(self) -> List[TrainerLoadRead]:
        await TrainerService(self.db).ensure_default_trainers()
        trainers = list(
            (
                await self.db.execute(
                    select(Trainer).where(Trainer.is_active.is_(True)).order_by(Trainer.slug.asc())
                )
            )
            .scalars()
            .all()
        )
        loads: List[TrainerLoadRead] = []
        for trainer in trainers:
            member_count = int(
                (
                    await self.db.execute(
                        select(func.count(Assignment.id)).where(
                            Assignment.trainer_id == trainer.id,
                            Assignment.is_active.is_(True),
                        )
                    )
                ).scalar_one()
            )
            ai_msgs = int(
                (
                    await self.db.execute(
                        select(func.count(AIChat.id)).where(AIChat.trainer_id == trainer.id)
                    )
                ).scalar_one()
            )
            loads.append(
                TrainerLoadRead(
                    trainer_id=trainer.id,
                    slug=trainer.slug,
                    name=trainer.name,
                    active_members=member_count,
                    total_ai_messages=ai_msgs,
                )
            )
        return loads

    async def get_safety_cases(self) -> SafetyCasesResponse:
        flagged_stmt = (
            select(AIChat)
            .where(AIChat.safety_flagged.is_(True))
            .order_by(AIChat.created_at.desc())
            .limit(50)
        )
        flagged_chats = list((await self.db.execute(flagged_stmt)).scalars().all())

        reports_stmt = (
            select(Report)
            .where(Report.status == ReportStatus.OPEN)
            .order_by(Report.created_at.desc())
            .limit(50)
        )
        open_reports = list((await self.db.execute(reports_stmt)).scalars().all())

        return SafetyCasesResponse(
            flagged_ai_chats=[
                FlaggedSafetyCaseRead(
                    source="ai_chat",
                    record_id=c.id,
                    member_id=c.member_id,
                    reason=c.safety_reason or "safety_flagged",
                    created_at=c.created_at,
                )
                for c in flagged_chats
            ],
            open_reports=[
                FlaggedSafetyCaseRead(
                    source="report",
                    record_id=r.id,
                    member_id=r.reported_user_id,
                    reason=f"[{r.category.value}] {r.reason}",
                    created_at=r.created_at,
                )
                for r in open_reports
            ],
        )

    async def generate_boss_bot_summary(
        self, llm: LLMProvider, admin_id: uuid.UUID
    ) -> BossBotSummaryResponse:
        attendance = await self.get_attendance_metrics()
        inactive = await self.get_inactive_members(days=14)
        expiring = await self.get_expiring_subscriptions(days=7)
        trainer_load = await self.get_trainer_load()
        safety = await self.get_safety_cases()

        # Anonymized aggregate metrics only — no member names, emails, or health data
        metrics_payload = {
            "attendance": attendance.model_dump(),
            "inactive_members_count": len(inactive),
            "expiring_subscriptions_count": len(expiring),
            "trainer_loads": [
                {"trainer": t.name, "active_members": t.active_members}
                for t in trainer_load
            ],
            "flagged_ai_safety_count": len(safety.flagged_ai_chats),
            "open_reports_count": len(safety.open_reports),
        }

        messages = [
            {
                "role": "system",
                "content": (
                    "You are Boss Bot, the gym owner's executive AI assistant. "
                    "Summarize today's gym operations concisely in 3-5 bullet points with actionable next steps."
                ),
            },
            {
                "role": "user",
                "content": f"Aggregate gym metrics (no PII): {json.dumps(metrics_payload)}",
            },
        ]
        result = await llm.generate_text(messages=messages, temperature=0.4)
        await self.audit.log(
            action="admin.boss_bot.summary",
            resource_type="dashboard",
            actor_id=admin_id,
        )
        await self.db.commit()
        return BossBotSummaryResponse(
            generated_at=datetime.now(timezone.utc),
            metrics=metrics_payload,
            summary=result.content,
        )
