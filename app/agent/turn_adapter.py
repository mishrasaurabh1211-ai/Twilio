"""M2 dialogue-controller adapter implementing M1's TurnService protocol."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any, Dict

from app.contracts import Language
from app.prompts.policy import contains_prohibited_request
from app.sessions import CallSession

LOGGER = logging.getLogger(__name__)

_FALLBACK_SAFE_REPLY = (
    "I cannot ask for sensitive personal numbers like bank or ID details. "
    "Let us continue with your basic eligibility details instead."
)
_EMPTY_UTTERANCE_REPLY = "I did not hear a complete request. Please try again."
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


def _normalize_language(raw_lang: str) -> Language:
    code = (raw_lang or "en").lower().split("-")[0]
    if code == "hi":
        return Language.HI
    if code == "bn":
        return Language.BN
    return Language.EN


def _chunk_sentences(text: str) -> list[str]:
    """Split reply into sentence-sized chunks for responsive barge-in cancellation."""
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text.strip()) if p.strip()]
    return parts if parts else [text.strip()]


def _extract_reply_text(result: Any) -> str:
    """Unwrap plain text from a TurnOutput object or string."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result.strip()
    for attr in ("reply_text", "text", "reply", "message", "response"):
        value = getattr(result, attr, None)
        if isinstance(value, str):
            return value.strip()
    return str(result).strip()


class M2TurnService:
    """Bridges Twilio ConversationRelay turns to the M2 dialogue controller."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller
        self._sessions: Dict[str, Any] = {}
        self._last_transport_lang: Dict[str, Language] = {}
        self._lock = asyncio.Lock()

    async def _get_or_create_state(self, call_sid: str, language: Language) -> Any:
        async with self._lock:
            state = self._sessions.get(call_sid)
            if state is None:
                if callable(getattr(self.controller, "new_session", None)):
                    state = self.controller.new_session(
                        session_id=call_sid, language=language
                    )
                else:
                    state = SimpleNamespace(
                        session_id=call_sid, language=language
                    )
                self._sessions[call_sid] = state
                self._last_transport_lang[call_sid] = language
            elif self._last_transport_lang.get(call_sid) != language:
                # Only update if the transport layer itself switched languages
                state.language = language
                self._last_transport_lang[call_sid] = language
            return state

    async def drop_session(self, call_sid: str) -> None:
        """Async-safe cleanup hook to clear per-call M2 state on disconnect."""
        async with self._lock:
            self._sessions.pop(call_sid, None)
            self._last_transport_lang.pop(call_sid, None)

    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        clean = " ".join(utterance.split())
        if not clean:
            yield _EMPTY_UTTERANCE_REPLY
            return

        language = _normalize_language(session.language)
        state = await self._get_or_create_state(session.call_sid, language)

        # Run synchronous M2 logic off the event loop so Twilio pings & barge-in stay responsive
        raw_result: Any = await asyncio.to_thread(
            self.controller.handle_turn, state, clean
        )
        reply_text = _extract_reply_text(raw_result)

        if not reply_text:
            yield _EMPTY_UTTERANCE_REPLY
            return

        # Defense-in-depth PII guardrail before yielding to ConversationRelay TTS
        if contains_prohibited_request(reply_text):
            LOGGER.warning("Blocked prohibited PII request in M2 reply")
            yield _FALLBACK_SAFE_REPLY
            return

        # Yield sentence-by-sentence so VoiceRelayHandler.is_current() cancels quickly on barge-in
        for idx, chunk in enumerate(_chunk_sentences(reply_text)):
            yield chunk if idx == 0 else f" {chunk}"
