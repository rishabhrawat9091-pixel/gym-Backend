"""Workout logs, attendance, and streak repository."""

import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fitness import Attendance, Exercise, Streak, WorkoutLog


class FitnessRepository:
    """Data access layer for workout logs, attendance, and streaks."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_workout_log(
        self,
        member_id: uuid.UUID,
        logged_date: date,
        exercises: List[Dict[str, Any]],
        duration_min: int,
        workout_plan_id: Optional[uuid.UUID] = None,
        notes: Optional[str] = None,
    ) -> WorkoutLog:
        log = WorkoutLog(
            member_id=member_id,
            workout_plan_id=workout_plan_id,
            logged_date=logged_date,
            exercises=exercises,
            duration_min=duration_min,
            notes=notes,
        )
        self.db.add(log)
        await self.db.flush()
        return log

    async def list_workout_logs(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[WorkoutLog], int]:
        stmt = (
            select(WorkoutLog)
            .where(WorkoutLog.member_id == member_id)
            .order_by(WorkoutLog.logged_date.desc(), WorkoutLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(WorkoutLog.id)).where(WorkoutLog.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def list_all_workout_dates(self, member_id: uuid.UUID) -> List[date]:
        stmt = select(WorkoutLog.logged_date).where(WorkoutLog.member_id == member_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_all_workouts_for_progress(self, member_id: uuid.UUID) -> List[WorkoutLog]:
        stmt = select(WorkoutLog).where(WorkoutLog.member_id == member_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_attendance_for_date(
        self, member_id: uuid.UUID, local_date: date
    ) -> Optional[Attendance]:
        stmt = select(Attendance).where(
            Attendance.member_id == member_id,
            Attendance.local_date == local_date,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_attendance(
        self,
        member_id: uuid.UUID,
        checked_in_at: datetime,
        local_date: date,
        source: str = "manual",
    ) -> Attendance:
        att = Attendance(
            member_id=member_id,
            checked_in_at=checked_in_at,
            local_date=local_date,
            source=source,
        )
        self.db.add(att)
        await self.db.flush()
        return att

    async def list_attendance(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[Attendance], int]:
        stmt = (
            select(Attendance)
            .where(Attendance.member_id == member_id)
            .order_by(Attendance.local_date.desc())
            .limit(limit)
            .offset(offset)
        )
        count_stmt = select(func.count(Attendance.id)).where(Attendance.member_id == member_id)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def list_all_attendance_dates(self, member_id: uuid.UUID) -> List[date]:
        stmt = select(Attendance.local_date).where(Attendance.member_id == member_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_streak(self, member_id: uuid.UUID) -> Optional[Streak]:
        stmt = select(Streak).where(Streak.member_id == member_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def upsert_streak(
        self,
        member_id: uuid.UUID,
        current_streak: int,
        longest_streak: int,
        last_completed_date: Optional[date],
        evaluated_date: date,
    ) -> Streak:
        streak = await self.get_streak(member_id)
        if streak is None:
            streak = Streak(
                member_id=member_id,
                current_streak=current_streak,
                longest_streak=longest_streak,
                last_completed_date=last_completed_date,
                evaluated_date=evaluated_date,
            )
            self.db.add(streak)
        else:
            streak.current_streak = current_streak
            streak.longest_streak = longest_streak
            streak.last_completed_date = last_completed_date
            streak.evaluated_date = evaluated_date
        await self.db.flush()
        return streak

    async def list_exercises(
        self,
        category: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Exercise], int]:
        stmt = select(Exercise).where(Exercise.is_active.is_(True))
        count_stmt = select(func.count(Exercise.id)).where(Exercise.is_active.is_(True))
        if category:
            stmt = stmt.where(func.lower(Exercise.category) == category.lower())
            count_stmt = count_stmt.where(func.lower(Exercise.category) == category.lower())
        stmt = stmt.order_by(Exercise.category.asc(), Exercise.name.asc()).limit(limit).offset(offset)
        items = list((await self.db.execute(stmt)).scalars().all())
        total = int((await self.db.execute(count_stmt)).scalar_one())
        return items, total

    async def get_exercise(self, exercise_id: uuid.UUID) -> Optional[Exercise]:
        stmt = select(Exercise).where(Exercise.id == exercise_id)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_exercise_by_name(self, name: str) -> Optional[Exercise]:
        stmt = select(Exercise).where(func.lower(Exercise.name) == name.strip().lower())
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create_exercise(
        self,
        name: str,
        category: str,
        muscle_group: str,
        description: str,
        default_sets: int,
        default_reps: int,
        default_weight_kg: float,
        created_by: Optional[uuid.UUID] = None,
    ) -> Exercise:
        exercise = Exercise(
            name=name.strip(),
            category=category.strip(),
            muscle_group=muscle_group.strip(),
            description=description.strip(),
            default_sets=default_sets,
            default_reps=default_reps,
            default_weight_kg=default_weight_kg,
            created_by=created_by,
        )
        self.db.add(exercise)
        await self.db.flush()
        return exercise

    async def delete_exercise(self, exercise: Exercise) -> None:
        await self.db.delete(exercise)
        await self.db.flush()
