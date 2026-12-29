from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.knowledge.loader import (
    ALLOWED_FIELDS,
    ApplicationStatus,
    Documents,
    OfflineStep,
    SourceRef,
)

TriBool = Literal["T", "F", "U"]
Verdict = Literal[
    "potentially_eligible",
    "appears_ineligible",
    "more_information_needed",
    "undetermined",
]


class Language(str, Enum):
    EN = "en-IN"
    HI = "hi-IN"
    BN = "bn-IN"


class DialogueStage(str, Enum):
    GREETING = "greeting"
    LANGUAGE_SELECT = "language_select"
    DISCOVERY = "discovery"
    COLLECTING = "collecting"
    EXPLAINING = "explaining"
    CONFIRMING_SMS = "confirming_sms"
    CLOSED = "closed"


class SlotStatus(str, Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class SlotValue(BaseModel):
    value: Any = None
    status: SlotStatus = SlotStatus.UNKNOWN
    raw_utterance: Optional[str] = None
    needs_confirmation: bool = False


class CallerProfile(BaseModel):
    """Typed caller slots validated against M3's ALLOWED_FIELDS (no phone/Aadhaar/OTP)."""

    slots: Dict[str, SlotValue] = Field(default_factory=dict)
    revision: int = 0

    @field_validator("slots")
    @classmethod
    def validate_allowed_keys(cls, v: Dict[str, SlotValue]) -> Dict[str, SlotValue]:
        unknown = set(v.keys()) - ALLOWED_FIELDS
        if unknown:
            raise ValueError(
                f"Unsupported profile slot(s): {sorted(unknown)}. "
                f"Allowed: {sorted(ALLOWED_FIELDS)}"
            )
        return v

    def set_slot(
        self,
        field: str,
        value: Any,
        *,
        status: SlotStatus = SlotStatus.CONFIRMED,
        raw_utterance: Optional[str] = None,
        needs_confirmation: bool = False,
    ) -> bool:
        """Update a slot; returns True if an existing confirmed value changed."""
        if field not in ALLOWED_FIELDS:
            raise ValueError(f"Unsupported slot field: '{field}'")
        prev = self.slots.get(field)
        changed = (
            prev is not None
            and prev.status == SlotStatus.CONFIRMED
            and (prev.value != value or status != SlotStatus.CONFIRMED)
        )
        self.slots[field] = SlotValue(
            value=value,
            status=status,
            raw_utterance=raw_utterance,
            needs_confirmation=needs_confirmation,
        )
        return changed

    def confirmed_values(self) -> Dict[str, Any]:
        """Only confirmed slots are passed to M3's deterministic evaluator."""
        return {
            k: v.value
            for k, v in self.slots.items()
            if v.status == SlotStatus.CONFIRMED and v.value is not None
        }


# --- Typed views over M3's existing return payloads ---

class SchemeCandidate(BaseModel):
    scheme_id: str
    version: str
    localized_names: Dict[str, str]
    jurisdiction: str
    category: str
    benefits_summary: str
    localized_benefits_summary: Optional[Dict[str, str]] = None
    application_status: ApplicationStatus
    score: int


class SearchSchemesResult(BaseModel):
    ok: bool
    candidates: List[SchemeCandidate] = Field(default_factory=list)
    needs_clarification: bool = False
    message: Optional[str] = None
    error_code: Optional[str] = None


class CriterionTrace(BaseModel):
    rule_id: str
    field: str
    op: str
    expected: Any
    actual: Any
    result: TriBool
    evidence_ref: str


class AssessmentResult(BaseModel):
    ok: bool
    scheme_id: Optional[str] = None
    rule_version: Optional[str] = None
    verdict: Optional[Verdict] = None
    reason: Optional[str] = None
    traces: List[CriterionTrace] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    exclusions: List[str] = Field(default_factory=list)
    application_status: Optional[ApplicationStatus] = None
    error_code: Optional[str] = None
    message: Optional[str] = None
    profile_revision: Optional[int] = None


class ActionableSchemePlan(BaseModel):
    scheme_id: str
    rule_version: str
    localized_names: Dict[str, str]
    application_status: ApplicationStatus
    deadline: Optional[str] = None
    application_link: Optional[str] = None
    documents: Documents
    offline_steps: List[OfflineStep] = Field(default_factory=list)
    sources: List[SourceRef] = Field(default_factory=list)


class FollowUpItem(BaseModel):
    scheme_id: str
    missing_fields: List[str] = Field(default_factory=list)


class ActionPlanResult(BaseModel):
    ok: bool
    plan_revision: str
    disclaimer: str
    actionable_schemes: List[ActionableSchemePlan] = Field(default_factory=list)
    follow_up_needed: List[FollowUpItem] = Field(default_factory=list)


# --- Session, messaging, and M1 <-> M2 turn contracts ---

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


class ConversationMessage(BaseModel):
    role: Literal["caller", "assistant"]
    text: str
    turn_id: int
    interrupted: bool = False


class SessionState(BaseModel):
    """Per-call state shared across M1, M2, and M4. Never pass phone numbers to the LLM."""

    call_id: str
    language: Language = Language.EN
    stage: DialogueStage = DialogueStage.GREETING
    intent: Optional[str] = None
    candidate_scheme_ids: List[str] = Field(default_factory=list)
    profile: CallerProfile = Field(default_factory=CallerProfile)
    assessments: Dict[str, AssessmentResult] = Field(default_factory=dict)
    action_plan: Optional[ActionPlanResult] = None
    recipient_verified: bool = False
    consent_state: ConsentState = ConsentState.NOT_ASKED
    consented_plan_revision: Optional[str] = None
    send_state: SendState = SendState.NOT_SENT
    turn_id: int = 0
    history: List[ConversationMessage] = Field(default_factory=list)
    last_activity: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def invalidate_on_profile_change(self) -> None:
        """Increment profile revision and clear stale verdicts, plans, and consent."""
        self.profile.revision += 1
        self.assessments.clear()
        self.action_plan = None
        if self.consent_state in {ConsentState.PENDING, ConsentState.GRANTED}:
            self.consent_state = ConsentState.INVALIDATED
            self.consented_plan_revision = None

    def can_dispatch_sms(self) -> bool:
        """Deterministic guard checked before M4's send_plan is ever invoked."""
        return (
            self.recipient_verified
            and self.consent_state == ConsentState.GRANTED
            and self.action_plan is not None
            and self.consented_plan_revision == self.action_plan.plan_revision
            and self.send_state == SendState.NOT_SENT
        )


class ReplyChunk(BaseModel):
    """Maps 1:1 to Twilio Conversation Relay outbound text events."""

    text: str
    turn_id: int
    last: bool = False
    interruptible: bool = True


class TurnOutput(BaseModel):
    """Return value of handle_turn(session, utterance) consumed by M1."""

    turn_id: int
    profile_revision: int
    chunks: List[ReplyChunk]
    proposed_action: Literal["none", "send_sms", "end_call"] = "none"
    plan_revision: Optional[str] = None


class SendPlanResult(BaseModel):
    """Expected return contract from M4's send_plan(session, plan)."""

    ok: bool
    send_state: SendState
    plan_revision: Optional[str] = None
    error_code: Optional[str] = None
    message: Optional[str] = None