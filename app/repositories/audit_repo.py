"""Audit log repository."""

import uuid
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact_dict
from app.models.audit import AuditLog


class AuditRepository:
    """Data access layer for immutable audit logs."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def record(
        self,
        action: str,
        resource_type: str,
        actor_id: Optional[uuid.UUID] = None,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        safe_metadata = redact_dict(metadata or {})
        entry = AuditLog(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=safe_metadata,
            ip_address=ip_address,
        )
        self.db.add(entry)
        await self.db.flush()
        return entry
