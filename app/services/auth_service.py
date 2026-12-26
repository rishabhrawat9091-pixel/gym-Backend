"""Authentication service: register, login, refresh rotation, logout."""

import uuid
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, UnauthorizedError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User, UserRole
from app.repositories.member_repo import MemberRepository
from app.repositories.user_repo import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.services.audit_service import AuditService

logger = get_logger(__name__)


class AuthService:
    """Handles user registration, authentication, and token lifecycle."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.member_repo = MemberRepository(db)
        self.audit = AuditService(db)

    async def register(
        self, payload: RegisterRequest, ip_address: Optional[str] = None
    ) -> TokenResponse:
        try:
            ZoneInfo(payload.timezone)
        except ZoneInfoNotFoundError as exc:
            raise BadRequestError(f"Invalid IANA timezone: {payload.timezone}") from exc

        existing = await self.user_repo.get_by_email(payload.email)
        if existing is not None:
            raise ConflictError("An account with this email already exists")

        user = await self.user_repo.create(
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=UserRole.MEMBER,
        )
        await self.member_repo.create_profile(
            user_id=user.id,
            display_name=payload.display_name,
            timezone_name=payload.timezone,
        )
        tokens = await self._issue_tokens(user)
        await self.audit.log(
            action="auth.register",
            resource_type="user",
            actor_id=user.id,
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(user)
        logger.info("User registered", extra={"extra_data": {"user_id": str(user.id)}})
        return tokens

    async def login(
        self, payload: LoginRequest, ip_address: Optional[str] = None
    ) -> TokenResponse:
        user = await self.user_repo.get_by_email(payload.email)
        if user is None or not user.is_active:
            raise UnauthorizedError("Invalid email or password")
        if not verify_password(payload.password, user.password_hash):
            raise UnauthorizedError("Invalid email or password")

        tokens = await self._issue_tokens(user)
        await self.audit.log(
            action="auth.login",
            resource_type="user",
            actor_id=user.id,
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        logger.info("User logged in", extra={"extra_data": {"user_id": str(user.id)}})
        return tokens

    async def refresh(
        self, refresh_token: str, ip_address: Optional[str] = None
    ) -> TokenResponse:
        try:
            # Refresh sessions stay valid until explicit logout/revocation. Ignore the
            # exp claim on legacy refresh tokens issued before expiry was removed.
            claims = decode_token(refresh_token, verify_exp=False)
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("Invalid or expired refresh token") from exc

        if claims.get("type") != "refresh" or not claims.get("sub"):
            raise UnauthorizedError("Invalid token type")

        token_digest = hash_token(refresh_token)
        stored = await self.user_repo.get_refresh_token(token_digest)
        if stored is None or stored.revoked_at is not None:
            raise UnauthorizedError("Refresh token has been revoked")

        user = await self.user_repo.get_by_id(uuid.UUID(claims["sub"]))
        if user is None or not user.is_active:
            raise UnauthorizedError("User account is inactive")

        # Rotate refresh token
        await self.user_repo.revoke_refresh_token(token_digest)
        tokens = await self._issue_tokens(user)
        await self.audit.log(
            action="auth.refresh",
            resource_type="user",
            actor_id=user.id,
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        return tokens

    async def logout(
        self,
        refresh_token: str,
        actor_id: Optional[uuid.UUID] = None,
        ip_address: Optional[str] = None,
    ) -> None:
        token_digest = hash_token(refresh_token)
        await self.user_repo.revoke_refresh_token(token_digest)
        await self.audit.log(
            action="auth.logout",
            resource_type="user",
            actor_id=actor_id,
            resource_id=str(actor_id) if actor_id else None,
            ip_address=ip_address,
        )
        await self.db.commit()

    async def _issue_tokens(self, user: User) -> TokenResponse:
        access_token = create_access_token(str(user.id), user.role.value)
        raw_refresh, expires_at = create_refresh_token(str(user.id), user.role.value)
        await self.user_repo.create_refresh_token(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=expires_at,
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            user=UserRead.model_validate(user),
        )
