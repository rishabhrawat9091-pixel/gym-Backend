"""Idempotent seed script: 1 admin, 3 AI trainers, 9 members, plans, and sample playlists."""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import hash_password
from app.db.session import async_session_factory
from app.models.member import ConsentType
from app.models.social import MusicPlatform, Playlist
from app.models.subscription import SubscriptionStatus
from app.models.user import UserRole
from app.repositories.fitness_repo import FitnessRepository
from app.repositories.member_repo import MemberRepository
from app.repositories.subscription_repo import SubscriptionRepository
from app.repositories.user_repo import UserRepository
from app.services.trainer_service import TrainerService

logger = get_logger(__name__)

DEFAULT_EXERCISES = [
    ("Sitting leg extension", "Legs", "Quads", "Control the eccentric and squeeze quads at the top of each rep.", 4, 12, 25.0),
    ("Back Squat", "Legs", "Quads & Glutes", "Keep chest proud, brace core, and drive evenly through mid-foot.", 4, 8, 70.0),
    ("Romanian Deadlift", "Legs", "Hamstrings", "Hinge at hips with a flat back until hamstrings feel a deep stretch.", 3, 10, 60.0),
    ("Walking Lunges", "Legs", "Glutes & Quads", "Step forward cleanly and keep front knee tracking over toes.", 3, 12, 15.0),
    ("Calf Raise", "Legs", "Calves", "Pause at full stretch and full contraction on each rep.", 4, 15, 40.0),
    ("Bench Press", "Chest", "Chest", "Retract shoulder blades and press smoothly to full lockout.", 4, 8, 60.0),
    ("Incline Dumbbell Press", "Chest", "Upper Chest", "Lower dumbbells with control to chest level and press up.", 3, 10, 20.0),
    ("Lat Pulldown", "Back", "Lats", "Pull elbows toward hips without swinging your torso.", 4, 10, 50.0),
    ("Barbell Row", "Back", "Upper Back", "Maintain a flat back and pull bar to lower ribcage.", 4, 8, 55.0),
    ("Seated Cable Row", "Back", "Mid Back", "Squeeze shoulder blades together for one full second.", 3, 12, 45.0),
    ("Overhead Press", "Shoulders", "Delts", "Keep glutes tight and press bar slightly back over mid-head.", 3, 10, 35.0),
    ("Dumbbell Lateral Raise", "Shoulders", "Side Delts", "Raise arms to shoulder height with a slight elbow bend.", 3, 12, 10.0),
    ("Face Pull", "Shoulders", "Rear Delts", "Pull rope toward forehead while externally rotating shoulders.", 3, 15, 15.0),
    ("Bicep Curl", "Arms", "Biceps", "Strict elbows, full stretch at bottom, pause at top.", 3, 12, 12.0),
    ("Tricep Pushdown", "Arms", "Triceps", "Keep elbows pinned to ribs and extend completely.", 3, 12, 25.0),
    ("Hanging Leg Raise", "Core", "Abs", "Avoid swinging; curl pelvis upward cleanly.", 3, 12, 0.0),
    ("Russian Twist", "Core", "Obliques", "Rotate shoulders side to side under control.", 3, 20, 8.0),
    ("Plank", "Core", "Core", "Keep body in a straight line and brace abs hard.", 3, 60, 0.0),
    ("Treadmill Run", "Cardio", "Endurance", "Steady aerobic pace for conditioning.", 1, 20, 0.0),
    ("Rowing Machine", "Cardio", "Full Body", "Drive with legs first, then hinge and pull.", 1, 10, 0.0),
    ("Hip Flexor Stretch", "Mobility", "Hips", "Hold gently and breathe into the stretch.", 2, 30, 0.0),
    ("Dead Hang", "Mobility", "Shoulders & Grip", "Relax shoulders and lengthen spine.", 2, 30, 0.0),
]


async def seed_database(db: AsyncSession) -> dict[str, int]:
    """Seed 1 admin, 3 trainers, and 9 members idempotently."""
    user_repo = UserRepository(db)
    member_repo = MemberRepository(db)
    sub_repo = SubscriptionRepository(db)
    trainer_service = TrainerService(db)

    # 1. Seed 3 AI trainers
    trainers = await trainer_service.ensure_default_trainers()

    # 2. Seed default subscription plan
    plan = await sub_repo.get_plan_by_name("Monthly Pro")
    if plan is None:
        plan = await sub_repo.create_plan(
            name="Monthly Pro",
            duration_days=30,
            price_cents=4999,
            currency="USD",
            features=["Full Gym Access", "AI Trainer Coaching", "Workout & Diet Plans"],
        )

    # 3. Seed 1 admin
    admin = await user_repo.get_by_email("admin@bossgym.ai")
    if admin is None:
        admin = await user_repo.create(
            email="admin@bossgym.ai",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )

    # 4. Seed 9 members (3 per trainer via balanced auto-assign)
    members_created = 0
    now = datetime.now(timezone.utc)
    for idx in range(1, 10):
        email = f"member{idx}@bossgym.ai"
        member = await user_repo.get_by_email(email)
        if member is None:
            member = await user_repo.create(
                email=email,
                password_hash=hash_password("MemberPass123!"),
                role=UserRole.MEMBER,
            )
            profile = await member_repo.create_profile(
                user_id=member.id,
                display_name=f"Member {idx}",
                timezone_name="UTC",
            )
            profile.age = 20 + idx
            profile.goal = "Strength and conditioning"
            await member_repo.upsert_consent(
                user_id=member.id,
                consent_type=ConsentType.AI_HEALTH_DATA,
                granted=True,
            )
            await sub_repo.create_subscription(
                member_id=member.id,
                plan_id=plan.id,
                status=SubscriptionStatus.ACTIVE,
                starts_at=now - timedelta(days=5),
                ends_at=now + timedelta(days=25),
            )
            await trainer_service.get_or_assign_trainer(member.id)
            members_created += 1

    # 5. Seed exercise catalog idempotently
    fitness_repo = FitnessRepository(db)
    exercises_created = 0
    for name, category, muscle_group, desc, sets, reps, weight in DEFAULT_EXERCISES:
        if await fitness_repo.get_exercise_by_name(name) is None:
            await fitness_repo.create_exercise(
                name=name,
                category=category,
                muscle_group=muscle_group,
                description=desc,
                default_sets=sets,
                default_reps=reps,
                default_weight_kg=weight,
                created_by=admin.id,
            )
            exercises_created += 1

    # 6. Seed a sample public playlist
    existing_playlists, _ = await (
        __import__("app.repositories.social_repo", fromlist=["SocialRepository"])
        .SocialRepository(db)
        .list_playlists(admin.id, limit=1, offset=0)
    )
    if not existing_playlists:
        db.add(
            Playlist(
                created_by=admin.id,
                title="Boss Gym PR Anthems",
                platform=MusicPlatform.SPOTIFY,
                url="https://open.spotify.com/playlist/37i9dQZF1DX76Wlfdnj7AP",
                mood_tag="high-energy",
                is_public=True,
            )
        )

    await db.commit()
    return {
        "admins": 1,
        "trainers": len(trainers),
        "members_created": members_created,
        "exercises_created": exercises_created,
    }


async def main() -> None:
    async with async_session_factory() as session:
        summary = await seed_database(session)
        logger.info("Database seeded", extra={"extra_data": summary})


if __name__ == "__main__":
    asyncio.run(main())
