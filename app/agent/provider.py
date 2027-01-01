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
    "switch_language",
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


_BOUNDARY_L = r"(?:^|[\s,।.!?;:\"'()])"
_BOUNDARY_R = r"(?=$|[\s,।.!?;:\"'()])"

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_BENGALI_RE = re.compile(r"[\u0980-\u09FF]")

_LANG_BN_RE = re.compile(
    r"(?:\b(?:bengali|bangla)\b|বাংলা(?:\u09af\u09bc|\u09df|তে)?|बंगाली|बांग्ला)",
    re.IGNORECASE,
)
_LANG_HI_RE = re.compile(
    r"(?:\bhindi\b|हिन्दी|हिंदी|হিন্দি(?:তে)?)",
    re.IGNORECASE,
)
_LANG_EN_RE = re.compile(
    r"(?:\benglish\b|अंग्रेज़ी|अंग्रेजी|इंग्लिश|ইংরেজি(?:তে)?|ইংলিশ(?:ে)?)",
    re.IGNORECASE,
)

_LANG_SWITCH_ONLY_RE = re.compile(
    r"^\s*(?:"
    r"(?:please\s+)?(?:(?:can|could)\s+you\s+)?(?:please\s+)?"
    r"(?:(?:speak|talk|switch|change|reply|respond|continue)(?:\s+(?:to|in))?\s+)?"
    r"(?:bengali|bangla|hindi|english)(?:\s+please)?[.?!]*"
    r"|(?:कृपया\s+)?(?:हिंदी|हिन्दी|बंगाली|बांग्ला|अंग्रेज़ी|अंग्रेजी|इंग्लिश)"
    r"(?:\s+में)?(?:\s+(?:बात\s*कर(?:ें|ो|िए)|बोल(?:ें|ो|िए|िये)|बता(?:एं|एँ|ओ|इए)|जवाब\s*द(?:ें|ो|ीजिए)))?[।.?!]*"
    r"|(?:দয়া\s*করে\s+|অনুগ্রহ\s*করে\s+)?(?:বাংলা(?:\u09af\u09bc|\u09df|তে)?|হিন্দি(?:তে)?|ইংরেজি(?:তে)?|ইংলিশ(?:ে)?)"
    r"(?:\s+(?:কথা\s*বলুন|বলুন|বলেন|উত্তর\s*দিন))?[।.?!]*"
    r")\s*$",
    re.IGNORECASE,
)

_CORRECTION_RE = re.compile(
    r"(?:\b(?:actually|sorry|wait|correction|change|mistake|meant)\b"
    r"|असल\s*में|माफ़\s*कीजिए|माफ\s*कीजिए|रुकिए|गलती|बदल"
    r"|আসলে|দুঃখিত|দাঁড়ান|ভুল|বদলান|পরিবর্তন)",
    re.IGNORECASE,
)
_AGE_RE = re.compile(
    r"(?:\b(?:i am|i'm|age is|age|turned)\s+(\d{1,3})\b"
    r"|\b(\d{1,3})\s*(?:years?\s*old|yrs?)\b"
    r"|(?:उम्र|आयु)\s*(\d{1,3})"
    r"|(\d{1,3})\s*(?:साल|वर्ष)"
    r"|বয়স\s*(\d{1,3})"
    r"|(\d{1,3})\s*বছর)",
    re.IGNORECASE,
)
_BARE_INT_RE = re.compile(r"^\s*(\d{1,3})\s*$")
_YES_RE = re.compile(
    rf"(?:\b(?:yes|yeah|yep|sure|please send|go ahead|ok|okay|haan|han|theek\s+hai|thik\s+ache)\b"
    rf"|{_BOUNDARY_L}(?:हाँ|हां|जी\s*हाँ|जी\s*हां|ठीक\s*है|सही\s*है|भेज\s*दीजिए|भेज\s*दो|भेजें"
    rf"|হ্যাঁ|হাঁ|জি\s*হ্যাঁ|ঠিক\s*আছে|অবশ্যই|পাঠান|পাঠিয়ে\s*দিন){_BOUNDARY_R})",
    re.IGNORECASE,
)
_NO_RE = re.compile(
    rf"(?:\b(?:no|nope|don't|do not|decline|cancel|skip sms|nahi|nahin)\b"
    rf"|{_BOUNDARY_L}(?:नहीं|नही|ना|मत\s*भेज(?:ें|ो|िए)|नहीं\s*चाहिए|रद्द\s*करें"
    rf"|না|নয়|নই|পাঠাবেন\s*না|দরকার\s*নেই|বাতিল\s*করুন){_BOUNDARY_R})",
    re.IGNORECASE,
)
_UNKNOWN_RE = re.compile(
    r"(?:\b(?:don't know|do not know|not sure|no idea|skip)\b"
    r"|पता\s*नहीं|मालूम\s*नहीं|याद\s*नहीं|निश्चित\s*नहीं|छोड़\s*द(?:ें|ीजिए|ो)"
    r"|জানি\s*না|জানা\s*নেই|মনে\s*নেই|নিশ্চিত\s*নই|বাদ\s*দিন)",
    re.IGNORECASE,
)
_GOODBYE_RE = re.compile(
    r"(?:\b(?:goodbye|bye|hang up|end call)\b"
    r"|अलविदा|कॉल\s*(?:बंद|काट)\s*कर|फोन\s*(?:रख|बंद)\s*कर"
    r"|বিদায়|কল\s*(?:কাটুন|বন্ধ\s*করুন)|ফোন\s*(?:রাখুন|বন্ধ\s*করুন))",
    re.IGNORECASE,
)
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
_NOT_STUDENT_RE = re.compile(
    r"(?:\b(?:not a student|no longer a student)\b"
    r"|(?:छात्र|छात्रा|विद्यार्थी|स्टूडेंट)\s*नहीं"
    r"|(?:ছাত্র|ছাত্রী|শিক্ষার্থী)\s*(?:নই|নয়|না))",
    re.IGNORECASE,
)
_IS_STUDENT_RE = re.compile(
    r"(?:\b(?:i am a student|i'm a student|currently a student)\b"
    r"|(?:मैं|मेरा\s*बच्चा)?\s*(?:छात्र|छात्रा|विद्यार्थी|स्टूडेंट)\s*(?:हूँ|हूं|है)"
    r"|আমি\s*(?:একজন\s*)?(?:ছাত্র|ছাত্রী|শিক্ষার্থী))",
    re.IGNORECASE,
)


def _detect_language(text: str) -> Optional[Language]:
    """Detect explicit language switch requests first, then Devanagari/Bengali script.

    Never auto-switch back to English on ASCII text alone so callers who switched
    to Hindi or Bengali stay in that locale unless they explicitly request English.
    """
    if _LANG_BN_RE.search(text):
        return Language.BN
    if _LANG_HI_RE.search(text):
        return Language.HI
    if _LANG_EN_RE.search(text):
        return Language.EN
    if _BENGALI_RE.search(text):
        return Language.BN
    if _DEVANAGARI_RE.search(text):
        return Language.HI
    return None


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
        detected_lang = _detect_language(text)

        if _GOODBYE_RE.search(text):
            return TurnInterpretation(intent="goodbye", language=detected_lang)

        is_correction = bool(_CORRECTION_RE.search(text))
        extracted: Dict[str, Any] = {}

        # Extract age (supports ASCII, Devanagari, and Bengali numerals)
        age_match = _AGE_RE.search(text)
        if age_match:
            val = next((g for g in age_match.groups() if g is not None), None)
            if val is not None:
                extracted["age"] = int(val)
        elif pending_field == "age":
            bare = _BARE_INT_RE.match(text)
            if bare:
                extracted["age"] = int(bare.group(1))

        # Extract student status only from explicit self-statements or direct answer
        if _NOT_STUDENT_RE.search(text):
            extracted["student"] = False
        elif _IS_STUDENT_RE.search(text):
            extracted["student"] = True
        elif pending_field == "student":
            if _NO_RE.search(text) and not _UNKNOWN_RE.search(text):
                extracted["student"] = False
            elif _YES_RE.search(text):
                extracted["student"] = True

        # Extract BPL card if directly answered
        if pending_field == "bpl_card":
            if _NO_RE.search(text) and not _UNKNOWN_RE.search(text):
                extracted["bpl_card"] = False
            elif _YES_RE.search(text):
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
            if _NO_RE.search(text) and not _UNKNOWN_RE.search(text):
                return TurnInterpretation(intent="consent_no", language=detected_lang)
            if _YES_RE.search(text):
                return TurnInterpretation(intent="consent_yes", language=detected_lang)

        # Explicit request to read or repeat application steps aloud
        if not extracted and _REPEAT_STEPS_RE.search(text):
            return TurnInterpretation(intent="repeat_steps", language=detected_lang)

        # Explicit language-only switch request (avoids running a zero-hit scheme search)
        if detected_lang is not None and not extracted and _LANG_SWITCH_ONLY_RE.match(text):
            return TurnInterpretation(intent="switch_language", language=detected_lang)

        # Caller does not know / skips the pending field
        if pending_field and not extracted and _UNKNOWN_RE.search(text):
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
