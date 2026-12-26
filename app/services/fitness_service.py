"""Workout logs, attendance check-ins, progress, and timezone-aware streak service."""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.fitness import Attendance, Exercise, WorkoutLog
from app.models.social import ActivityEvent, ActivityType
from app.models.user import User, UserRole
from app.repositories.fitness_repo import FitnessRepository
from app.repositories.member_repo import MemberRepository
from app.schemas.fitness import (
    ExerciseCatalogCreate,
    StreakRead,
    WorkoutLogCreate,
    WorkoutProgressRead,
)
from app.services.audit_service import AuditService


def compute_streaks(
    completed_dates: Set[date],
    planned_days: List[int],
    today_local: date,
) -> Tuple[int, int, Optional[date]]:
    """
    Calculate (current_streak, longest_streak, last_completed_date).

    Rest days (weekdays not in planned_days) do not break streaks.
    """
    if not completed_dates:
        return 0, 0, None

    planned_set = set(planned_days) if planned_days else {0, 1, 2, 3, 4, 5, 6}
    last_completed = max(completed_dates)
    earliest = min(completed_dates)

    # Current streak: walk backwards from today_local
    current = 0
    cursor = today_local
    while cursor >= earliest:
        if cursor in completed_dates:
            current += 1
        elif cursor == today_local:
            # Today is not over yet; don't penalize an unfinished planned day
            pass
        elif cursor.weekday() not in planned_set:
            # Rest day does not break the streak
            pass
        else:
            break
        cursor -= timedelta(days=1)

    # Longest streak: walk forward from earliest to today_local
    longest = 0
    running = 0
    cursor = earliest
    end_date = max(today_local, last_completed)
    while cursor <= end_date:
        if cursor in completed_dates:
            running += 1
            if running > longest:
                longest = running
        elif cursor.weekday() not in planned_set:
            # Rest day preserves running streak
            pass
        elif cursor < today_local:
            running = 0
        cursor += timedelta(days=1)

    return current, longest, last_completed


class FitnessService:
    """Business logic for workouts, attendance, progress, and streaks."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = FitnessRepository(db)
        self.member_repo = MemberRepository(db)
        self.audit = AuditService(db)

    async def _member_tz_and_planned(self, member_id: uuid.UUID) -> Tuple[ZoneInfo, str, List[int]]:
        profile = await self.member_repo.get_profile(member_id)
        tz_name = profile.timezone if profile and profile.timezone else "UTC"
        planned_days = profile.planned_days if profile and profile.planned_days else [0, 2, 4]
        return ZoneInfo(tz_name), tz_name, planned_days

    async def log_workout(
        self,
        member_id: uuid.UUID,
        payload: WorkoutLogCreate,
        ip_address: Optional[str] = None,
    ) -> WorkoutLog:
        tz, _, _ = await self._member_tz_and_planned(member_id)
        target_date = payload.logged_date or datetime.now(tz).date()
        exercises_data = [e.model_dump() for e in payload.exercises]
        log = await self.repo.create_workout_log(
            member_id=member_id,
            logged_date=target_date,
            exercises=exercises_data,
            duration_min=payload.duration_min,
            workout_plan_id=payload.workout_plan_id,
            notes=payload.notes,
        )
        self.db.add(ActivityEvent(user_id=member_id, event_type=ActivityType.WORKOUT_COMPLETED, metadata_json={"duration_min": log.duration_min, "date": str(log.logged_date), "exercise_count": len(log.exercises)}))
        await self._recalculate_streak(member_id)
        await self.audit.log(
            action="workout.log.create",
            resource_type="workout_log",
            actor_id=member_id,
            resource_id=str(log.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(log)
        return log

    async def list_workout_logs(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[WorkoutLog], int]:
        return await self.repo.list_workout_logs(member_id, limit=limit, offset=offset)

    async def get_progress(self, member_id: uuid.UUID) -> WorkoutProgressRead:
        tz, _, _ = await self._member_tz_and_planned(member_id)
        today_local = datetime.now(tz).date()
        logs = await self.repo.list_all_workouts_for_progress(member_id)
        total = len(logs)
        total_min = sum(item.duration_min for item in logs)
        avg_min = round(total_min / total, 2) if total > 0 else 0.0
        cutoff_7 = today_local - timedelta(days=7)
        cutoff_30 = today_local - timedelta(days=30)
        last_7 = sum(1 for item in logs if item.logged_date >= cutoff_7)
        last_30 = sum(1 for item in logs if item.logged_date >= cutoff_30)
        return WorkoutProgressRead(
            total_workouts=total,
            total_minutes=total_min,
            avg_duration_min=avg_min,
            workouts_last_7_days=last_7,
            workouts_last_30_days=last_30,
        )

    async def check_in(
        self,
        member_id: uuid.UUID,
        source: str = "manual",
        ip_address: Optional[str] = None,
    ) -> Attendance:
        tz, _, _ = await self._member_tz_and_planned(member_id)
        now_utc = datetime.now(timezone.utc)
        today_local = now_utc.astimezone(tz).date()

        existing = await self.repo.get_attendance_for_date(member_id, today_local)
        if existing is not None:
            raise ConflictError("Already checked in today")

        att = await self.repo.create_attendance(
            member_id=member_id,
            checked_in_at=now_utc,
            local_date=today_local,
            source=source,
        )
        await self._recalculate_streak(member_id)
        await self.audit.log(
            action="attendance.check_in",
            resource_type="attendance",
            actor_id=member_id,
            resource_id=str(att.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(att)
        return att

    async def list_attendance(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Attendance], int]:
        return await self.repo.list_attendance(member_id, limit=limit, offset=offset)

    async def get_streak(self, member_id: uuid.UUID) -> StreakRead:
        tz, tz_name, planned_days = await self._member_tz_and_planned(member_id)
        today_local = datetime.now(tz).date()
        current, longest, last_completed = await self._recalculate_streak(member_id)
        await self.db.commit()
        return StreakRead(
            member_id=member_id,
            timezone=tz_name,
            planned_days=planned_days,
            current_streak=current,
            longest_streak=longest,
            last_completed_date=last_completed,
            evaluated_date=today_local,
        )

    async def _recalculate_streak(
        self, member_id: uuid.UUID
    ) -> Tuple[int, int, Optional[date]]:
        tz, _, planned_days = await self._member_tz_and_planned(member_id)
        today_local = datetime.now(tz).date()
        workout_dates = await self.repo.list_all_workout_dates(member_id)
        att_dates = await self.repo.list_all_attendance_dates(member_id)
        completed = set(workout_dates) | set(att_dates)
        current, longest, last_completed = compute_streaks(
            completed_dates=completed,
            planned_days=planned_days,
            today_local=today_local,
        )
        await self.repo.upsert_streak(
            member_id=member_id,
            current_streak=current,
            longest_streak=longest,
            last_completed_date=last_completed,
            evaluated_date=today_local,
        )
        return current, longest, last_completed

    async def list_exercises(
        self,
        category: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Exercise], int]:
        return await self.repo.list_exercises(category=category, limit=limit, offset=offset)

    async def create_exercise(
        self,
        payload: ExerciseCatalogCreate,
        user: User,
        ip_address: Optional[str] = None,
    ) -> Exercise:
        existing = await self.repo.get_exercise_by_name(payload.name)
        if existing is not None:
            raise ConflictError(f"Exercise '{payload.name}' already exists")
        exercise = await self.repo.create_exercise(
            name=payload.name,
            category=payload.category,
            muscle_group=payload.muscle_group,
            description=payload.description,
            default_sets=payload.default_sets,
            default_reps=payload.default_reps,
            default_weight_kg=payload.default_weight_kg,
            created_by=user.id,
        )
        await self.audit.log(
            action="exercise.create",
            resource_type="exercise",
            actor_id=user.id,
            resource_id=str(exercise.id),
            metadata={"category": exercise.category},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(exercise)
        await cache.delete_prefix("exercises:list:")
        return exercise

    async def delete_exercise(
        self,
        exercise_id: uuid.UUID,
        user: User,
        ip_address: Optional[str] = None,
    ) -> None:
        exercise = await self.repo.get_exercise(exercise_id)
        if exercise is None:
            raise NotFoundError("Exercise not found")
        if exercise.created_by != user.id and user.role != UserRole.ADMIN:
            raise ForbiddenError("Only the creator or an admin can delete this exercise")
        await self.repo.delete_exercise(exercise)
        await self.audit.log(
            action="exercise.delete",
            resource_type="exercise",
            actor_id=user.id,
            resource_id=str(exercise_id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await cache.delete_prefix("exercises:list:")
