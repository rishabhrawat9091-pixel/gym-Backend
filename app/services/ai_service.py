"""AI trainer chat (SSE), history, and structured plan generation service."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator, Dict, List, Optional, Tuple, Type, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache
from app.core.config import get_settings
from app.core.exceptions import BadRequestError, ForbiddenError, RateLimitError
from app.models.ai import AIChat, ChatRole, DietPlan, WorkoutPlan
from app.models.member import ConsentType, MemberProfile
from app.models.trainer import Trainer
from app.repositories.ai_repo import AIRepository
from app.repositories.fitness_repo import FitnessRepository
from app.repositories.member_repo import MemberRepository
from app.schemas.ai import (
    DietPlanGenerateRequest,
    DietPlanPayload,
    WorkoutPlanGenerateRequest,
    WorkoutPlanPayload,
    WorkoutPlanRead,
)
from app.services.audit_service import AuditService
from app.services.llm import FALLBACK_CHAT_MESSAGE, LLMProvider, LLMResult
from app.services.safety import (
    CORE_SAFETY_RULES,
    check_user_message_safety,
    has_granted_consent,
    is_minor,
    wrap_untrusted_text,
)
from app.services.trainer_service import TrainerService

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class AIService:
    """Orchestrates AI trainer chat and plan generation with safety & privacy guards."""

    def __init__(self, db: AsyncSession, llm: LLMProvider) -> None:
        self.db = db
        self.llm = llm
        self.repo = AIRepository(db)
        self.member_repo = MemberRepository(db)
        self.fitness_repo = FitnessRepository(db)
        self.trainer_service = TrainerService(db)
        self.audit = AuditService(db)
        self.settings = get_settings()

    async def _require_ai_eligibility(
        self, member_id: uuid.UUID
    ) -> Tuple[Optional[MemberProfile], Trainer]:
        profile = await self.member_repo.get_profile(member_id)

        ai_consent = await self.member_repo.get_latest_consent(
            member_id, ConsentType.AI_HEALTH_DATA
        )
        if not has_granted_consent(ai_consent):
            raise ForbiddenError(
                "AI health data consent is required before using the AI trainer"
            )

        if is_minor(profile):
            guardian_consent = await self.member_repo.get_latest_consent(
                member_id, ConsentType.GUARDIAN
            )
            if not has_granted_consent(guardian_consent):
                raise ForbiddenError(
                    "Guardian consent is required for members under 18"
                )

        today_utc = datetime.now(timezone.utc).date()
        usage = await self.repo.get_usage(member_id, today_utc)
        if usage is not None and usage.total_tokens >= self.settings.AI_DAILY_TOKEN_LIMIT:
            raise RateLimitError("Daily AI token limit reached. Please try again tomorrow.")

        assignment = await self.trainer_service.get_or_assign_trainer(member_id)
        return profile, assignment.trainer

    def _build_anonymized_profile_summary(self, profile: Optional[MemberProfile]) -> str:
        """Build anonymized fitness context without names, emails, or contacts."""
        if profile is None:
            return "No fitness profile details provided yet."
        minor_note = (
            "MINOR_UNDER_18: Yes (NO weight-loss calorie targets allowed)."
            if is_minor(profile)
            else "MINOR_UNDER_18: No."
        )
        payload = {
            "age": profile.age,
            "height_cm": profile.height_cm,
            "weight_kg": profile.weight_kg,
            "goal": profile.goal,
            "diet_preference": profile.diet_preference,
            "injuries": profile.injuries,
            "conditions": profile.conditions,
            "planned_days": profile.planned_days,
        }
        return f"{minor_note}\nFitness Profile (anonymized): {json.dumps(payload)}"

    async def _build_recent_logs_summary(self, member_id: uuid.UUID) -> str:
        logs, _ = await self.fitness_repo.list_workout_logs(member_id, limit=5, offset=0)
        if not logs:
            return "Recent workouts: none logged."
        items = [
            {"date": str(log.logged_date), "duration_min": log.duration_min}
            for log in logs
        ]
        return f"Recent workouts: {json.dumps(items)}"

    async def _build_system_prompt(
        self, trainer: Trainer, profile: Optional[MemberProfile], member_id: uuid.UUID,
        include_health_data: bool = True,
    ) -> str:
        profile_ctx = self._build_anonymized_profile_summary(profile) if include_health_data else "Health profile context omitted because AI health data consent is not granted."
        logs_ctx = await self._build_recent_logs_summary(member_id) if include_health_data else "Workout history omitted because AI health data consent is not granted."
        return (
            f"{trainer.persona_prompt}\n\n"
            f"{CORE_SAFETY_RULES}\n\n"
            f"MEMBER CONTEXT (no PII):\n{profile_ctx}\n{logs_ctx}"
        )

    async def stream_chat(
        self,
        member_id: uuid.UUID,
        user_message: str,
        ip_address: Optional[str] = None,
    ) -> AsyncIterator[str]:
        """Validate safety & consent, then yield SSE events for trainer response."""
        profile = await self.member_repo.get_profile(member_id)
        ai_consent = await self.member_repo.get_latest_consent(member_id, ConsentType.AI_HEALTH_DATA)
        has_consent = has_granted_consent(ai_consent)
        if is_minor(profile):
            guardian = await self.member_repo.get_latest_consent(member_id, ConsentType.GUARDIAN)
            if not has_granted_consent(guardian):
                raise ForbiddenError("Guardian consent is required for members under 18")
        today_utc = datetime.now(timezone.utc).date()
        usage = await self.repo.get_usage(member_id, today_utc)
        if usage is not None and usage.total_tokens >= self.settings.AI_DAILY_TOKEN_LIMIT:
            raise RateLimitError("Daily AI token limit reached. Please try again tomorrow.")
        assignment = await self.trainer_service.get_or_assign_trainer(member_id)
        trainer = assignment.trainer

        safety = check_user_message_safety(user_message)
        if safety.blocked and safety.response_message:
            await self.repo.add_chat_message(
                member_id=member_id,
                trainer_id=trainer.id,
                role=ChatRole.USER,
                content=user_message,
                safety_flagged=safety.safety_flagged,
                safety_reason=safety.reason,
            )
            await self.repo.add_chat_message(
                member_id=member_id,
                trainer_id=trainer.id,
                role=ChatRole.ASSISTANT,
                content=safety.response_message,
                safety_flagged=safety.safety_flagged,
                safety_reason=safety.reason,
            )
            await self.audit.log(
                action="ai.safety.flagged",
                resource_type="ai_chat",
                actor_id=member_id,
                metadata={"reason": safety.reason},
                ip_address=ip_address,
            )
            await self.db.commit()

            async def safety_stream() -> AsyncIterator[str]:
                yield f"data: {json.dumps({'chunk': safety.response_message, 'safety_flagged': True})}\n\n"
                yield f"data: {json.dumps({'done': True})}\n\n"

            return safety_stream()

        system_prompt = await self._build_system_prompt(trainer, profile, member_id, include_health_data=has_consent)
        recent_chats = await self.repo.get_recent_chat(member_id, limit=6)
        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for chat in recent_chats:
            messages.append({"role": chat.role.value, "content": chat.content})
        messages.append({"role": "user", "content": wrap_untrusted_text(user_message)})

        await self.repo.add_chat_message(
            member_id=member_id,
            trainer_id=trainer.id,
            role=ChatRole.USER,
            content=user_message,
        )
        await self.db.commit()

        async def event_stream() -> AsyncIterator[str]:
            collected: List[str] = []
            async for chunk in self.llm.stream_chat(messages=messages, temperature=0.7):
                collected.append(chunk)
                yield f"data: {json.dumps({'chunk': chunk})}\n\n"

            full_reply = "".join(collected) or FALLBACK_CHAT_MESSAGE
            await self.repo.add_chat_message(
                member_id=member_id,
                trainer_id=trainer.id,
                role=ChatRole.ASSISTANT,
                content=full_reply,
            )
            est_prompt = max(1, sum(len(m["content"]) for m in messages) // 4)
            est_completion = max(1, len(full_reply) // 4)
            await self.repo.record_usage(
                member_id=member_id,
                usage_date=datetime.now(timezone.utc).date(),
                prompt_tokens=est_prompt,
                completion_tokens=est_completion,
            )
            await self.db.commit()
            yield f"data: {json.dumps({'done': True})}\n\n"

        return event_stream()

    async def get_history(
        self, member_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> Tuple[List[AIChat], int]:
        return await self.repo.list_chat_history(member_id, limit=limit, offset=offset)

    async def generate_workout_plan(
        self,
        member_id: uuid.UUID,
        payload: WorkoutPlanGenerateRequest,
        ip_address: Optional[str] = None,
        previous_plan_title: Optional[str] = None,
    ) -> WorkoutPlan:
        profile, trainer = await self._require_ai_eligibility(member_id)
        if profile is None or (profile.age is None and not profile.goal):
            raise BadRequestError(
                "Please complete your profile (age and fitness goal) before generating a workout plan"
            )
        if payload.focus:
            safety = check_user_message_safety(payload.focus)
            if safety.blocked:
                raise BadRequestError(safety.response_message or "Unsafe workout focus requested")

        system_prompt = await self._build_system_prompt(trainer, profile, member_id)
        days_count = payload.days_per_week or (
            len(profile.planned_days) if profile and profile.planned_days else 3
        )
        rotation_note = (
            f" Rotate and change the exercises from the previous month's plan ('{previous_plan_title}') to ensure progression and variety."
            if previous_plan_title
            else ""
        )
        user_instruction = (
            "Return ONLY valid JSON matching this schema: "
            '{"title": str, "days": [{"day_of_week": int (0-6), "focus": str, '
            '"exercises": [{"name": str, "sets": int (1-12), "reps": str, "rest_seconds": int (15-300)}]}], '
            '"safety_notes": [str]}. '
            f"Create a {days_count}-day workout plan.{rotation_note}"
        )
        if payload.focus:
            user_instruction += f" Focus: {wrap_untrusted_text(payload.focus)}"

        parsed = await self._generate_validated_json(
            member_id=member_id,
            system_prompt=system_prompt,
            user_prompt=user_instruction,
            schema_cls=WorkoutPlanPayload,
        )
        planned_days = sorted({d.day_of_week for d in parsed.days})
        saved = await self.repo.save_workout_plan(
            member_id=member_id,
            trainer_id=trainer.id,
            title=parsed.title,
            plan_json=parsed.model_dump(),
            planned_days=planned_days,
        )

        # Sync AI-generated exercises into the exercises catalog table
        for day in parsed.days:
            for ex in day.exercises:
                existing = await self.fitness_repo.get_exercise_by_name(ex.name)
                if existing is None:
                    try:
                        reps_int = int(str(ex.reps).split("-")[0].strip())
                    except ValueError:
                        reps_int = 10
                    await self.fitness_repo.create_exercise(
                        name=ex.name,
                        category=day.focus[:60] if day.focus else "AI Plan",
                        muscle_group=day.focus[:75] if day.focus else "Full Body",
                        description=f"AI Trainer assigned ({ex.sets} sets x {ex.reps} reps, {ex.rest_seconds}s rest).",
                        default_sets=ex.sets,
                        default_reps=max(1, reps_int),
                        default_weight_kg=0.0,
                        created_by=None,
                    )

        await self.audit.log(
            action="ai.workout_plan.generate",
            resource_type="workout_plan",
            actor_id=member_id,
            resource_id=str(saved.id),
            metadata={"rotated_from": previous_plan_title} if previous_plan_title else None,
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(saved)
        await cache.delete(f"workout_plan:current:{member_id}")
        await cache.delete_prefix("exercises:list:")
        return saved

    @staticmethod
    def to_workout_plan_read(
        plan: WorkoutPlan, was_auto_rotated: bool = False
    ) -> WorkoutPlanRead:
        created = plan.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        rotation_due = created + timedelta(days=30)
        remaining = max(0, (rotation_due - datetime.now(timezone.utc)).days)
        return WorkoutPlanRead(
            id=plan.id,
            member_id=plan.member_id,
            trainer_id=plan.trainer_id,
            title=plan.title,
            plan_json=plan.plan_json,
            planned_days=plan.planned_days,
            is_active=plan.is_active,
            created_at=created,
            rotation_due_at=rotation_due,
            days_until_rotation=remaining,
            was_auto_rotated=was_auto_rotated,
        )

    async def get_current_workout_plan(
        self,
        member_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> Optional[WorkoutPlanRead]:
        """Return active AI workout plan (Redis-cached); auto-rotate via AI after 30 days."""
        cache_key = f"workout_plan:current:{member_id}"
        cached = await cache.get_json(cache_key)
        if cached is not None:
            parsed = WorkoutPlanRead.model_validate(cached)
            if parsed.rotation_due_at is None or datetime.now(timezone.utc) < parsed.rotation_due_at:
                return parsed

        plans, _ = await self.repo.list_workout_plans(member_id, limit=5, offset=0)
        active = next((p for p in plans if p.is_active), None)
        if active is None:
            return None

        created = active.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) >= created + timedelta(days=30):
            # Auto-rotate after 1 month using AI trainer
            rotated = await self.generate_workout_plan(
                member_id=member_id,
                payload=WorkoutPlanGenerateRequest(),
                ip_address=ip_address,
                previous_plan_title=active.title,
            )
            result = self.to_workout_plan_read(rotated, was_auto_rotated=True)
            await cache.set_json(cache_key, result.model_dump(mode="json"))
            return result

        result = self.to_workout_plan_read(active, was_auto_rotated=False)
        await cache.set_json(cache_key, result.model_dump(mode="json"))
        return result

    async def list_workout_plans(
        self, member_id: uuid.UUID, limit: int = 10, offset: int = 0
    ) -> Tuple[List[WorkoutPlan], int]:
        return await self.repo.list_workout_plans(member_id, limit=limit, offset=offset)

    async def generate_diet_plan(
        self,
        member_id: uuid.UUID,
        payload: DietPlanGenerateRequest,
        ip_address: Optional[str] = None,
    ) -> DietPlan:
        profile, trainer = await self._require_ai_eligibility(member_id)
        if payload.goal_override:
            safety = check_user_message_safety(payload.goal_override)
            if safety.blocked:
                raise BadRequestError(safety.response_message or "Unsafe diet goal requested")

        minor_user = is_minor(profile)
        system_prompt = await self._build_system_prompt(trainer, profile, member_id)
        calorie_rule = (
            "Member is under 18: set daily_calories to null and DO NOT include weight-loss calorie targets."
            if minor_user
            else "daily_calories must be >= 1200 (no crash diets)."
        )
        user_instruction = (
            "Return ONLY valid JSON matching this schema: "
            '{"title": str, "daily_calories": int|null, '
            '"meals": [{"name": str, "items": [str], "protein_g": int|null}], '
            '"hydration_notes": str, "safety_notes": [str]}. '
            f"Include {payload.meals_per_day} meals per day. {calorie_rule}"
        )
        if payload.goal_override and not minor_user:
            user_instruction += f" Goal: {wrap_untrusted_text(payload.goal_override)}"

        parsed = await self._generate_validated_json(
            member_id=member_id,
            system_prompt=system_prompt,
            user_prompt=user_instruction,
            schema_cls=DietPlanPayload,
        )

        # Hard enforcement for minors: never persist weight-loss calorie targets
        if minor_user:
            parsed.daily_calories = None
            note = "Balanced nutrition for under-18 growth; no weight-loss calorie target."
            if note not in parsed.safety_notes:
                parsed.safety_notes.append(note)

        saved = await self.repo.save_diet_plan(
            member_id=member_id,
            trainer_id=trainer.id,
            title=parsed.title,
            daily_calories=parsed.daily_calories,
            plan_json=parsed.model_dump(),
        )
        await self.audit.log(
            action="ai.diet_plan.generate",
            resource_type="diet_plan",
            actor_id=member_id,
            resource_id=str(saved.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(saved)
        await cache.delete(f"workout_plan:current:{member_id}")
        await cache.delete_prefix("exercises:list:")
        return saved

    async def list_diet_plans(
        self, member_id: uuid.UUID, limit: int = 10, offset: int = 0
    ) -> Tuple[List[DietPlan], int]:
        return await self.repo.list_diet_plans(member_id, limit=limit, offset=offset)

    async def _generate_validated_json(
        self,
        member_id: uuid.UUID,
        system_prompt: str,
        user_prompt: str,
        schema_cls: Type[SchemaT],
    ) -> SchemaT:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        last_error = "Invalid JSON response"
        for attempt in range(2):
            result: LLMResult = await self.llm.generate_json(messages=messages, temperature=0.4)
            prompt_tokens = result.prompt_tokens or max(1, len(system_prompt + user_prompt) // 4)
            completion_tokens = result.completion_tokens or max(1, len(result.content) // 4)
            await self.repo.record_usage(
                member_id=member_id,
                usage_date=datetime.now(timezone.utc).date(),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
            if result.is_fallback:
                raise BadRequestError(result.content)

            try:
                raw_json = json.loads(result.content)
                return schema_cls.model_validate(raw_json)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)
                if attempt == 0:
                    messages.append({"role": "assistant", "content": result.content})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Your previous JSON was invalid ({last_error}). Return ONLY corrected valid JSON.",
                        }
                    )

        await self.db.commit()
        raise BadRequestError(f"Failed to generate a valid structured plan: {last_error}")
