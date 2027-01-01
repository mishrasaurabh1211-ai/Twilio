from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Optional, Protocol

from pydantic import BaseModel, Field

from app.contracts import DialogueStage, Language

IntentType = Literal[
    "search",
    "provide_info",
    "correct",
    "consent_yes",
    "consent_no",
    "unknown_answer",
    "repeat_steps",
    "goodbye",
    "clarify",
]


class TurnInterpretation(BaseModel):
    intent: IntentType = "clarify"
    search_query: Optional[str] = None
    language: Optional[Language] = None
    extracted_slots: Dict[str, Any] = Field(default_factory=dict)
    ambiguous_slots: List[str] = Field(default_factory=list)
    is_correction: bool = False


class LLMProvider(Protocol):
    """Thin adapter contract. Swap in GeminiProvider or OpenAIProvider without changing controller."""

    def interpret_turn(
        self,
        *,
        utterance: str,
        stage: DialogueStage,
        language: Language,
        known_slots: Dict[str, Any],
        pending_field: Optional[str],
    ) -> TurnInterpretation: ...


_CORRECTION_RE = re.compile(
    r"\b(actually|sorry|wait|correction|change|mistake|meant)\b", re.IGNORECASE
)
_AGE_RE = re.compile(
    r"(?:\b(?:i am|i'm|age is|age|turned)\s+(\d{1,3})\b|\b(\d{1,3})\s*(?:years?\s*old|yrs?)\b)",
    re.IGNORECASE,
)
_BARE_INT_RE = re.compile(r"^\s*(\d{1,3})\s*$")
_YES_RE = re.compile(r"\b(yes|yeah|yep|sure|please send|go ahead|ok|okay)\b", re.IGNORECASE)
_NO_RE = re.compile(r"\b(no|nope|don't|do not|decline|cancel|skip sms)\b", re.IGNORECASE)
_UNKNOWN_RE = re.compile(
    r"\b(don't know|do not know|not sure|no idea|skip)\b", re.IGNORECASE
)
_GOODBYE_RE = re.compile(r"\b(goodbye|bye|hang up|end call)\b", re.IGNORECASE)
_REPEAT_STEPS_RE = re.compile(
    r"(?:\b(?:read|repeat|say|speak|tell|give)\b[^.?!\n]{0,35}\b(?:steps?|plan|checklist|instructions?|guidance|aloud)\b"
    r"|\b(?:read|speak)\s+(?:it|them|that)?\s*aloud\b"
    r"|\brepeat\s+(?:that|it|please)\b"
    r"|(?:कदम|चरण|प्रक्रिया)[^.?!।\n]{0,25}(?:दोहरा|बता|पढ़|सुना)"
    r"|बोलकर\s*(?:बता|सुना|पढ़)"
    r"|फिर\s*से\s*बता"
    r"|(?:ধাপগুলো|ধাপ|পদ্ধতি)[^.?!।\n]{0,25}(?:বলুন|পড়ে|শোনান|আবার)"
    r"|মুখে\s*(?:বলুন|বলে)"
    r"|আবার\s*বলুন)",
    re.IGNORECASE,
)


class MockLLMProvider:
    """Deterministic zero-network provider for offline testing and Milestone 1 gate."""

    def interpret_turn(
        self,
        *,
        utterance: str,
        stage: DialogueStage,
        language: Language,
        known_slots: Dict[str, Any],
        pending_field: Optional[str],
    ) -> TurnInterpretation:
        text = utterance.strip()
        lower = text.lower()

        if _GOODBYE_RE.search(lower):
            return TurnInterpretation(intent="goodbye")

        detected_lang: Optional[Language] = None
        if "bengali" in lower or "bangla" in lower:
            detected_lang = Language.BN
        elif "hindi" in lower:
            detected_lang = Language.HI
        elif "english" in lower:
            detected_lang = Language.EN

        is_correction = bool(_CORRECTION_RE.search(lower))
        extracted: Dict[str, Any] = {}

        # Extract age
        age_match = _AGE_RE.search(text)
        if age_match:
            val = age_match.group(1) or age_match.group(2)
            extracted["age"] = int(val)
        elif pending_field == "age":
            bare = _BARE_INT_RE.match(text)
            if bare:
                extracted["age"] = int(bare.group(1))

        # Extract student status only from explicit self-statements or direct answer
        if re.search(r"\b(not a student|no longer a student)\b", lower):
            extracted["student"] = False
        elif re.search(r"\b(i am a student|i'm a student|currently a student)\b", lower):
            extracted["student"] = True
        elif pending_field == "student":
            if _NO_RE.search(lower) and not _UNKNOWN_RE.search(lower):
                extracted["student"] = False
            elif _YES_RE.search(lower):
                extracted["student"] = True

        # Extract BPL card if directly answered
        if pending_field == "bpl_card":
            if _NO_RE.search(lower) and not _UNKNOWN_RE.search(lower):
                extracted["bpl_card"] = False
            elif _YES_RE.search(lower):
                extracted["bpl_card"] = True

        # Corrections take priority over consent/normal flow
        if is_correction and extracted:
            return TurnInterpretation(
                intent="correct",
                language=detected_lang,
                extracted_slots=extracted,
                is_correction=True,
            )

        # Explicit consent handling only during CONFIRMING_SMS stage
        if stage == DialogueStage.CONFIRMING_SMS and not extracted:
            if _NO_RE.search(lower):
                return TurnInterpretation(intent="consent_no", language=detected_lang)
            if _YES_RE.search(lower):
                return TurnInterpretation(intent="consent_yes", language=detected_lang)

        # Explicit request to read or repeat application steps aloud
        if not extracted and _REPEAT_STEPS_RE.search(text):
            return TurnInterpretation(intent="repeat_steps", language=detected_lang)

        # Caller does not know / skips the pending field
        if pending_field and not extracted and _UNKNOWN_RE.search(lower):
            return TurnInterpretation(
                intent="unknown_answer",
                language=detected_lang,
            )

        if extracted:
            return TurnInterpretation(
                intent="provide_info",
                language=detected_lang,
                extracted_slots=extracted,
                is_correction=is_correction,
            )

        # Otherwise treat as scheme discovery query
        return TurnInterpretation(
            intent="search",
            search_query=text,
            language=detected_lang,
        )