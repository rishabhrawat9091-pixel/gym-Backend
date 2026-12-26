"""Audit logging service."""

import uuid
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit_repo import AuditRepository


class AuditService:
    """Service for recording security and compliance audit events."""

    def __init__(self, db: AsyncSession) -> None:
        self.repo = AuditRepository(db)

    async def log(
        self,
        action: str,
        resource_type: str,
        actor_id: Optional[uuid.UUID] = None,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> None:
        await self.repo.record(
            action=action,
            resource_type=resource_type,
            actor_id=actor_id,
            resource_id=resource_id,
            metadata=metadata,
            ip_address=ip_address,
        )
