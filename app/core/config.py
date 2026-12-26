"""Application configuration via pydantic-settings."""

from functools import lru_cache
from typing import Any, Dict, List
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Boss Gym AI"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/boss_gym_ai"

    JWT_SECRET_KEY: str = Field(
        default="change-me-to-a-long-random-secret-key-at-least-32-chars",
        min_length=16,
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    CORS_ORIGINS: List[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"]
    )
    RATE_LIMIT_PER_MINUTE: int = 60

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    AI_DAILY_TOKEN_LIMIT: int = 20000

    REDIS_URL: str = ""
    CACHE_TTL_SECONDS: int = 300

    @property
    def async_database_config(self) -> tuple[str, Dict[str, Any]]:
        """Normalize Postgres/Neon URLs for SQLAlchemy asyncpg."""
        raw_url = self.DATABASE_URL.strip()
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql+asyncpg://" + raw_url[len("postgres://") :]
        elif raw_url.startswith("postgresql://"):
            raw_url = "postgresql+asyncpg://" + raw_url[len("postgresql://") :]

        parsed = urlparse(raw_url)
        connect_args: Dict[str, Any] = {}
        if parsed.scheme == "postgresql+asyncpg" and parsed.query:
            params = dict(parse_qsl(parsed.query, keep_blank_values=True))
            sslmode = params.pop("sslmode", None)
            params.pop("channel_binding", None)
            if sslmode and sslmode != "disable":
                connect_args["ssl"] = "require" if sslmode == "require" else True
            raw_url = urlunparse(parsed._replace(query=urlencode(params)))

        return raw_url, connect_args


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
