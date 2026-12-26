"""AI trainer and assignment schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.trainer import AssignedBy


class TrainerRead(BaseModel):
    """AI trainer persona representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    specialty: str
    is_active: bool


class AssignmentRead(BaseModel):
    """Active member-to-trainer assignment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    member_id: uuid.UUID
    trainer_id: uuid.UUID
    assigned_by: AssignedBy
    is_active: bool
    assigned_at: datetime
    trainer: TrainerRead


class ReassignTrainerRequest(BaseModel):
    """Admin request to reassign a member to a different trainer."""

    member_id: uuid.UUID
    trainer_id: uuid.UUID
