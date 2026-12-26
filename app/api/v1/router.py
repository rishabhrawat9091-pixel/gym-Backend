"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    friends,
    floor,
    ai,
    attendance,
    auth,
    challenges,
    chat,
    members,
    music,
    reminders,
    streaks,
    subscriptions,
    trainers,
    workouts,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(friends.router)
api_router.include_router(floor.router)
api_router.include_router(members.router)
api_router.include_router(subscriptions.router)
api_router.include_router(workouts.router)
api_router.include_router(attendance.router)
api_router.include_router(streaks.router)
api_router.include_router(trainers.router)
api_router.include_router(ai.router)
api_router.include_router(challenges.router)
api_router.include_router(chat.router)
api_router.include_router(reminders.router)
api_router.include_router(music.router)
api_router.include_router(admin.router)
