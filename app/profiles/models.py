from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, StrictBool, field_validator

from app.contracts import ALLOWED_FIELDS


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ConsentStatus(str, Enum):
    GRANTED = "granted"
    WITHDRAWN = "withdrawn"
    DENIED = "denied"


class NotificationPreferences(BaseModel):
    sms_enabled: StrictBool = False
    scheme_updates: StrictBool = False
    deadline_reminders: StrictBool = False
    preferred_language: str = "en"

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        allowed = {"en", "hi", "bn"}
        v = value.strip().lower()
        if v not in allowed:
            raise ValueError(f"preferred_language must be one of {sorted(allowed)}")
        return v


class ConsentRecord(BaseModel):
    status: ConsentStatus
    timestamp: datetime = Field(default_factory=utc_now)
    purpose: str = "scheme_matching_and_notifications"


class ProfileCreateRequest(BaseModel):
    consent_given: StrictBool
    attributes: Dict[str, Any] = Field(default_factory=dict)
    areas_of_interest: List[str] = Field(default_factory=list)
    preferences: NotificationPreferences = Field(default_factory=NotificationPreferences)

    @field_validator("attributes")
    @classmethod
    def minimise_attributes(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        unknown = set(v.keys()) - ALLOWED_FIELDS
        if unknown:
            raise ValueError(
                f"Disallowed or unrecognised profile fields: {sorted(unknown)}. "
                f"Allowed: {sorted(ALLOWED_FIELDS)}"
            )
        return v


class ProfileUpdateRequest(BaseModel):
    attributes: Dict[str, Any] = Field(default_factory=dict)
    areas_of_interest: Optional[List[str]] = None

    @field_validator("attributes")
    @classmethod
    def minimise_attributes(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        unknown = set(v.keys()) - ALLOWED_FIELDS
        if unknown:
            raise ValueError(
                f"Disallowed or unrecognised profile fields: {sorted(unknown)}. "
                f"Allowed: {sorted(ALLOWED_FIELDS)}"
            )
        return v


class ConsentUpdateRequest(BaseModel):
    consent_given: StrictBool
    purpose: str = "scheme_matching_and_notifications"


class UserProfile(BaseModel):
    user_id: str
    attributes: Dict[str, Any] = Field(default_factory=dict)
    areas_of_interest: List[str] = Field(default_factory=list)
    preferences: NotificationPreferences = Field(default_factory=NotificationPreferences)
    consent: ConsentRecord
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
