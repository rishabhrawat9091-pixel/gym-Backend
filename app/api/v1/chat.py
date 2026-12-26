"""Member-to-member WebSocket chat, message history, blocks, and reports."""

import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.core.exceptions import AppError
from app.core.security import decode_token
from app.db.session import get_db
from app.models.social import Friendship, FriendshipStatus
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.social import DirectMessageRead, ReportCreate, ReportRead
from app.services.social_service import SocialService
from app.websockets.manager import ws_manager

router = APIRouter(prefix="/chat", tags=["chat"])


class DirectMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


async def _require_friend(db: AsyncSession, user_a: uuid.UUID, user_b: uuid.UUID) -> None:
    friendship_id = (await db.execute(select(Friendship.id).where(
        Friendship.status == FriendshipStatus.ACCEPTED,
        or_(and_(Friendship.requester_id == user_a, Friendship.addressee_id == user_b),
            and_(Friendship.addressee_id == user_a, Friendship.requester_id == user_b)),
    ))).scalar_one_or_none()
    if friendship_id is None:
        raise HTTPException(status_code=404, detail="Accepted friend not found")


@router.websocket("/ws")
async def chat_websocket(
    websocket: WebSocket,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Member-to-member WebSocket chat authenticated via Bearer/query JWT."""
    try:
        claims = decode_token(token)
        if claims.get("type") != "access" or not claims.get("sub"):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(user.id, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            raw_recipient = data.get("recipient_id")
            content = (data.get("content") or "").strip()
            if not raw_recipient or not content:
                await websocket.send_json({"error": "recipient_id and content are required"})
                continue

            try:
                recipient_id = uuid.UUID(str(raw_recipient))
                msg = await SocialService(db).send_direct_message(
                    sender_id=user.id,
                    recipient_id=recipient_id,
                    content=content,
                )
            except (ValueError, AppError) as exc:
                detail = exc.message if isinstance(exc, AppError) else "Invalid recipient_id"
                await websocket.send_json({"error": detail})
                continue

            payload = DirectMessageRead.model_validate(msg).model_dump(mode="json")
            await websocket.send_json(payload)
            await ws_manager.send_to_user(recipient_id, payload)
    except WebSocketDisconnect:
        ws_manager.disconnect(user.id, websocket)


@router.get("/messages/{peer_id}", response_model=PaginatedResponse[DirectMessageRead])
async def get_message_history(
    peer_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[DirectMessageRead]:
    """Get paginated direct message history with another member."""
    await _require_friend(db, current_user.id, peer_id)
    items, total = await SocialService(db).list_messages(
        current_user.id, peer_id, limit=limit, offset=offset
    )
    return PaginatedResponse(
        items=[DirectMessageRead.model_validate(m) for m in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/messages/{peer_id}", response_model=DirectMessageRead, status_code=status.HTTP_201_CREATED)
async def send_message(
    peer_id: uuid.UUID,
    payload: DirectMessageCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DirectMessageRead:
    """HTTP fallback for private friend messages when WebSocket is unavailable."""
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Message must not be blank")
    await _require_friend(db, current_user.id, peer_id)
    message = await SocialService(db).send_direct_message(current_user.id, peer_id, content)
    await ws_manager.send_to_user(peer_id, DirectMessageRead.model_validate(message).model_dump(mode="json"))
    return DirectMessageRead.model_validate(message)


@router.post("/blocks/{user_id}", response_model=MessageResponse)
async def block_member(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Block another member from sending direct messages."""
    await SocialService(db).block_user(current_user.id, user_id)
    return MessageResponse(message="User blocked")


@router.delete("/blocks/{user_id}", response_model=MessageResponse)
async def unblock_member(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Unblock a previously blocked member."""
    await SocialService(db).unblock_user(current_user.id, user_id)
    return MessageResponse(message="User unblocked")


@router.post("/reports", response_model=ReportRead, status_code=status.HTTP_201_CREATED)
async def report_abuse(
    payload: ReportCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReportRead:
    """Report a member or direct message for abuse or safety review."""
    report = await SocialService(db).create_report(
        current_user.id, payload, ip_address=get_client_ip(request)
    )
    return ReportRead.model_validate(report)
