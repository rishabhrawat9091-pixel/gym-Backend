"""Member profile and consent repository."""

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.member import Consent, ConsentType, MemberProfile


class MemberRepository:
    """Data access layer for member profiles and consents."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_profile(self, user_id: uuid.UUID) -> Optional[MemberProfile]:
        stmt = select(MemberProfile).where(MemberProfile.user_id == user_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def create_profile(
        self,
        user_id: uuid.UUID,
        display_name: str = "Member",
        timezone_name: str = "UTC",
    ) -> MemberProfile:
        profile = MemberProfile(
            user_id=user_id,
            display_name=display_name,
            timezone=timezone_name,
        )
        self.db.add(profile)
        await self.db.flush()
        return profile

    async def list_consents(self, user_id: uuid.UUID) -> List[Consent]:
        stmt = (
            select(Consent)
            .where(Consent.user_id == user_id)
            .order_by(Consent.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_latest_consent(
        self, user_id: uuid.UUID, consent_type: ConsentType
    ) -> Optional[Consent]:
        stmt = (
            select(Consent)
            .where(Consent.user_id == user_id, Consent.consent_type == consent_type)
            .order_by(Consent.created_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert_consent(
        self,
        user_id: uuid.UUID,
        consent_type: ConsentType,
        granted: bool,
        guardian_name: Optional[str] = None,
        guardian_contact: Optional[str] = None,
    ) -> Consent:
        now = datetime.now(timezone.utc)
        existing = await self.get_latest_consent(user_id, consent_type)
        if existing is not None:
            existing.granted = granted
            existing.guardian_name = guardian_name
            existing.guardian_contact = guardian_contact
            if granted:
                existing.granted_at = now
                existing.revoked_at = None
            else:
                existing.revoked_at = now
            await self.db.flush()
            return existing

        consent = Consent(
            user_id=user_id,
            consent_type=consent_type,
            granted=granted,
            guardian_name=guardian_name,
            guardian_contact=guardian_contact,
            granted_at=now if granted else None,
            revoked_at=None if granted else now,
        )
        self.db.add(consent)
        await self.db.flush()
        return consent
