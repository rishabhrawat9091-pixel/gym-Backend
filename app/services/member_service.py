"""Member profile, consent, export, and account deletion service."""

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.member import Consent, MemberProfile
from app.models.user import User
from app.repositories.member_repo import MemberRepository
from app.repositories.user_repo import UserRepository
from app.schemas.member import (
    ConsentCreate,
    ConsentRead,
    MemberExportResponse,
    MemberProfileRead,
    MemberProfileUpdate,
)
from app.services.audit_service import AuditService


class MemberService:
    """Business logic for member profiles, consents, export, and deletion."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.member_repo = MemberRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    async def get_profile(self, user_id: uuid.UUID) -> MemberProfile:
        profile = await self.member_repo.get_profile(user_id)
        if profile is None:
            raise NotFoundError("Member profile not found")
        return profile

    async def update_profile(
        self,
        user_id: uuid.UUID,
        payload: MemberProfileUpdate,
        ip_address: Optional[str] = None,
    ) -> MemberProfile:
        profile = await self.member_repo.get_profile(user_id)
        if profile is None:
            profile = await self.member_repo.create_profile(user_id=user_id)

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(profile, field, value)

        await self.audit.log(
            action="member.profile.update",
            resource_type="member_profile",
            actor_id=user_id,
            resource_id=str(profile.id),
            metadata={"updated_fields": sorted(update_data.keys())},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(profile)
        return profile

    async def set_consent(
        self,
        user_id: uuid.UUID,
        payload: ConsentCreate,
        ip_address: Optional[str] = None,
    ) -> Consent:
        consent = await self.member_repo.upsert_consent(
            user_id=user_id,
            consent_type=payload.consent_type,
            granted=payload.granted,
            guardian_name=payload.guardian_name,
            guardian_contact=payload.guardian_contact,
        )
        await self.audit.log(
            action="member.consent.update",
            resource_type="consent",
            actor_id=user_id,
            resource_id=str(consent.id),
            metadata={"consent_type": payload.consent_type.value, "granted": payload.granted},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(consent)
        return consent

    async def get_consents(self, user_id: uuid.UUID) -> List[Consent]:
        """Return the member's recorded consent states, newest first."""
        return await self.member_repo.list_consents(user_id)

    async def export_data(
        self, user: User, ip_address: Optional[str] = None
    ) -> MemberExportResponse:
        profile = await self.member_repo.get_profile(user.id)
        consents = await self.member_repo.list_consents(user.id)
        await self.audit.log(
            action="member.export",
            resource_type="user",
            actor_id=user.id,
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self.db.commit()
        return MemberExportResponse(
            user={
                "id": str(user.id),
                "email": user.email,
                "role": user.role.value,
                "created_at": user.created_at.isoformat(),
            },
            profile=MemberProfileRead.model_validate(profile) if profile else None,
            consents=[ConsentRead.model_validate(c) for c in consents],
            exported_at=datetime.now(timezone.utc),
        )

    async def delete_account(
        self, user: User, ip_address: Optional[str] = None
    ) -> None:
        await self.user_repo.soft_delete_user(user)
        await self.audit.log(
            action="member.delete",
            resource_type="user",
            actor_id=user.id,
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self.db.commit()
