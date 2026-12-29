from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ChangeType(str, Enum):
    NEW_SCHEME = "new_scheme"
    UPDATED_SCHEME = "updated_scheme"
    NO_CHANGE = "no_change"


class UpdateStatus(str, Enum):
    VERIFIED = "verified"
    PENDING_REVIEW = "pending_review"


class SchemeSnapshot(BaseModel):
    scheme_id: str
    name: str
    official_source_url: str
    version: int = 1
    content_hash: str
    last_verified_at: datetime = Field(default_factory=utc_now)
    payload: Dict[str, Any] = Field(default_factory=dict)


class StagedSchemeUpdate(BaseModel):
    update_id: str
    scheme_id: str
    change_type: ChangeType
    status: UpdateStatus
    changed_fields: List[str] = Field(default_factory=list)
    previous_version: Optional[int] = None
    proposed_hash: str
    official_source_url: str
    reason: str
    proposed_payload: Dict[str, Any] = Field(default_factory=dict)
    detected_at: datetime = Field(default_factory=utc_now)


class NotificationDraft(BaseModel):
    user_id: str
    scheme_id: str
    scheme_name: str
    language: str
    official_source_url: str
    message: str
    eligibility_status: str
    created_at: datetime = Field(default_factory=utc_now)
