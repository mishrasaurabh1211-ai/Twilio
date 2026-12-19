from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Generic, Literal, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


class Language(str, Enum):
    EN = "en-IN"
    HI = "hi-IN"
    BN = "bn-IN"


class SlotStatus(str, Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class SlotValue(BaseModel):
    value: Any = None
    status: SlotStatus = SlotStatus.UNKNOWN
    raw_utterance: str | None = None
    needs_confirmation: bool = False


class CallerProfile(BaseModel):
    """Typed slots passed to deterministic eligibility rules (no PII/phone/Aadhaar)."""
    slots: dict[str, SlotValue] = Field(default_factory=dict)
    revision: int = 0

    def confirmed_values(self) -> dict[str, Any]:
        return {
            k: v.value
            for k, v in self.slots.items()
            if v.status == SlotStatus.CONFIRMED and v.value is not None
        }


class TruthValue(str, Enum):
    TRUE = "T"
    FALSE = "F"
    UNKNOWN = "U"


class EligibilityVerdict(str, Enum):
    POTENTIALLY_ELIGIBLE = "potentially_eligible"  # T
    APPEARS_INELIGIBLE = "appears_ineligible"      # F
    MORE_INFO_NEEDED = "more_info_needed"          # U
    UNDETERMINED = "undetermined"                  # Unverified / incomplete coverage


class CriterionTrace(BaseModel):
    rule_id: str
    field: str
    result: TruthValue
    evidence_ref: str
    reason: str


class Assessment(BaseModel):
    scheme_id: str
    rule_version: str
    profile_revision: int
    verdict: EligibilityVerdict
    traces: list[CriterionTrace] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    exclusions_triggered: list[str] = Field(default_factory=list)


class ActionPlan(BaseModel):
    plan_revision: int
    profile_revision: int
    scheme_ids: list[str]
    mandatory_documents: list[str] = Field(default_factory=list)
    optional_documents: list[str] = Field(default_factory=list)
    official_links: list[str] = Field(default_factory=list)
    offline_steps: list[str] = Field(default_factory=list)


class ConsentState(str, Enum):
    NOT_ASKED = "not_asked"
    PENDING = "pending"
    GRANTED = "granted"
    DECLINED = "declined"
    INVALIDATED = "invalidated"


class SendState(str, Enum):
    NOT_SENT = "not_sent"
    CLAIMED = "claimed"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"


class ToolResult(BaseModel, Generic[T]):
    ok: bool
    data: T | None = None
    error_code: str | None = None
    error_message: str | None = None  # Never include PII


class SessionState(BaseModel):
    """Per-call state shared across M1/M2/M4. Never pass recipient_verified/phone to LLM."""
    call_id: str
    language: Language = Language.EN
    intent: str | None = None
    candidate_scheme_ids: list[str] = Field(default_factory=list)
    profile: CallerProfile = Field(default_factory=CallerProfile)
    assessments: dict[str, Assessment] = Field(default_factory=dict)
    action_plan: ActionPlan | None = None
    recipient_verified: bool = False
    consent_state: ConsentState = ConsentState.NOT_ASKED
    consented_plan_revision: int | None = None
    send_state: SendState = SendState.NOT_SENT
    turn_id: int = 0
    last_activity: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def invalidate_on_profile_change(self) -> None:
        self.profile.revision += 1
        self.assessments.clear()
        self.action_plan = None
        if self.consent_state in {ConsentState.PENDING, ConsentState.GRANTED}:
            self.consent_state = ConsentState.INVALIDATED
            self.consented_plan_revision = None


class ReplyChunk(BaseModel):
    text: str
    turn_id: int
    last: bool = False
    interruptible: bool = True


class TurnOutput(BaseModel):
    turn_id: int
    profile_revision: int
    chunks: list[ReplyChunk]
    proposed_action: Literal["none", "send_sms", "end_call"] = "none"