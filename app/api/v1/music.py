"""Music playlist link endpoints (links only, no audio hosting)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.social import PlaylistCreate, PlaylistRead
from app.services.social_service import SocialService

router = APIRouter(prefix="/music", tags=["music"])


@router.get("/playlists", response_model=PaginatedResponse[PlaylistRead])
async def list_playlists(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[PlaylistRead]:
    """List public and personal playlist links."""
    items, total = await SocialService(db).list_playlists(
        current_user.id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[PlaylistRead.model_validate(p) for p in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/playlists", response_model=PlaylistRead, status_code=status.HTTP_201_CREATED)
async def create_playlist(
    payload: PlaylistCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlaylistRead:
    """Save an external workout playlist link."""
    playlist = await SocialService(db).create_playlist(current_user.id, payload)
    return PlaylistRead.model_validate(playlist)


@router.delete("/playlists/{playlist_id}", response_model=MessageResponse)
async def delete_playlist(
    playlist_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Delete an owned playlist link (or any playlist for admin)."""
    await SocialService(db).delete_playlist(playlist_id, current_user)
    return MessageResponse(message="Playlist deleted")
