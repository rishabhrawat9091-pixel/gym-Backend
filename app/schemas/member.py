"""Member profile and consent schemas."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.member import ConsentType


class MemberProfileUpdate(BaseModel):
    """Create or update member profile."""

    display_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    age: Optional[int] = Field(default=None, ge=10, le=110)
    height_cm: Optional[float] = Field(default=None, gt=50, lt=300)
    weight_kg: Optional[float] = Field(default=None, gt=20, lt=400)
    goal: Optional[str] = Field(default=None, max_length=255)
    diet_preference: Optional[str] = Field(default=None, max_length=120)
    injuries: Optional[List[str]] = Field(default=None, max_length=20)
    conditions: Optional[List[str]] = Field(default=None, max_length=20)
    timezone: Optional[str] = Field(default=None, max_length=64)
    planned_days: Optional[List[int]] = Field(default=None, min_length=1, max_length=7)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: {value}") from exc
        return value

    @field_validator("planned_days")
    @classmethod
    def validate_planned_days(cls, value: Optional[List[int]]) -> Optional[List[int]]:
        if value is None:
            return value
        unique_days = sorted(set(value))
        if any(day < 0 or day > 6 for day in unique_days):
            raise ValueError("planned_days values must be between 0 (Monday) and 6 (Sunday)")
        return unique_days


class MemberProfileRead(BaseModel):
    """Member profile response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    display_name: str
    age: Optional[int] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    goal: Optional[str] = None
    diet_preference: Optional[str] = None
    injuries: List[str]
    conditions: List[str]
    timezone: str
    planned_days: List[int]
    updated_at: datetime


class ConsentCreate(BaseModel):
    """Grant or revoke consent."""

    consent_type: ConsentType
    granted: bool
    guardian_name: Optional[str] = Field(default=None, max_length=120)
    guardian_contact: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_guardian_fields(self) -> "ConsentCreate":
        if self.consent_type == ConsentType.GUARDIAN and self.granted:
            if not self.guardian_name or not self.guardian_contact:
                raise ValueError(
                    "guardian_name and guardian_contact are required when granting guardian consent"
                )
        return self


class ConsentRead(BaseModel):
    """Consent record response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    consent_type: ConsentType
    granted: bool
    guardian_name: Optional[str] = None
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    updated_at: datetime


class MemberExportResponse(BaseModel):
    """GDPR-style member data export."""

    user: Dict[str, Any]
    profile: Optional[MemberProfileRead] = None
    consents: List[ConsentRead]
    exported_at: datetime
