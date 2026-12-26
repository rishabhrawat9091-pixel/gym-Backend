"""Member profile, consent, export, and deletion endpoints."""

from typing import List

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.member import (
    ConsentCreate,
    ConsentRead,
    MemberExportResponse,
    MemberProfileRead,
    MemberProfileUpdate,
)
from app.services.member_service import MemberService

router = APIRouter(prefix="/members", tags=["members"])


@router.get("/me/profile", response_model=MemberProfileRead)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberProfileRead:
    """Get the authenticated member's profile."""
    profile = await MemberService(db).get_profile(current_user.id)
    return MemberProfileRead.model_validate(profile)


@router.put("/me/profile", response_model=MemberProfileRead)
async def update_my_profile(
    payload: MemberProfileUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberProfileRead:
    """Update the authenticated member's profile."""
    profile = await MemberService(db).update_profile(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return MemberProfileRead.model_validate(profile)


@router.post("/me/consents", response_model=ConsentRead)
async def update_my_consent(
    payload: ConsentCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConsentRead:
    """Grant or revoke AI health data or guardian consent."""
    consent = await MemberService(db).set_consent(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return ConsentRead.model_validate(consent)


@router.get("/me/consents", response_model=List[ConsentRead])
async def get_my_consents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[ConsentRead]:
    """Return the authenticated member's consent records, newest first."""
    consents = await MemberService(db).get_consents(current_user.id)
    return [ConsentRead.model_validate(consent) for consent in consents]


@router.get("/me/export", response_model=MemberExportResponse)
async def export_my_data(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberExportResponse:
    """Export the authenticated member's personal data."""
    return await MemberService(db).export_data(
        current_user, ip_address=get_client_ip(request)
    )


@router.delete("/me", response_model=MessageResponse)
async def delete_my_account(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Soft-delete and anonymize the authenticated member's account."""
    await MemberService(db).delete_account(
        current_user, ip_address=get_client_ip(request)
    )
    return MessageResponse(message="Account deleted")
