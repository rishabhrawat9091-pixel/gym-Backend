"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.cache import cache
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.db.session import get_db
from app.jobs.scheduler import start_scheduler, stop_scheduler

settings = get_settings()
configure_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Application startup and shutdown lifecycle."""
    logger.info("Starting Boss Gym AI", extra={"extra_data": {"env": settings.ENVIRONMENT}})
    if settings.ENVIRONMENT != "test":
        await cache.connect()
        start_scheduler()
    yield
    if settings.ENVIRONMENT != "test":
        stop_scheduler()
        await cache.close()
    logger.info("Shutting down Boss Gym AI")


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="Backend API for Boss Gym AI (Boss Bot, 3 AI Trainers, and Member Portal)",
        lifespan=lifespan,
    )

    register_exception_handlers(app)
    app.include_router(api_router)

    @app.get("/health", tags=["system"])
    async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
        await db.execute(text("SELECT 1"))
        cache_ok = await cache.ping()
        return {
            "status": "ok",
            "database": "ok",
            "cache": "ok" if cache_ok else "unavailable",
        }

    return app


app = CORSMiddleware(
    app=create_app(),
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
