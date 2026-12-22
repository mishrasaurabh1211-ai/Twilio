"""M2 dialogue-controller adapter implementing M1's TurnService protocol."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any, Protocol

from app.contracts import Language, SessionState, TurnOutput
from app.prompts.policy import contains_prohibited_request
from app.sessions import CallSession

LOGGER = logging.getLogger(__name__)

_FALLBACK_SAFE_REPLY = (
    "I cannot ask for sensitive personal numbers like bank or ID details. "
    "Let us continue with your basic eligibility details instead."
)
_EMPTY_UTTERANCE_REPLY = "I did not hear a complete request. Please try again."


def _normalize_language(raw_lang: str) -> Language:
    code = (raw_lang or "en").lower().split("-")[0]
    if code == "hi":
        return Language.HI
    if code == "bn":
        return Language.BN
    return Language.EN


class TurnController(Protocol):
    """The real M2 controller boundary consumed by the voice adapter."""

    def handle_turn(self, session: SessionState, utterance: str) -> TurnOutput: ...


class M2TurnService:
    """Bridges Twilio ConversationRelay turns to the M2 dialogue controller."""

    def __init__(self, controller: TurnController) -> None:
        self.controller = controller
        self._sessions: dict[str, SessionState] = {}
        self._last_transport_lang: dict[str, Language] = {}
        self._lock = asyncio.Lock()

    async def _get_or_create_state(
        self, call_sid: str, language: Language
    ) -> SessionState:
        async with self._lock:
            state = self._sessions.get(call_sid)
            if state is None:
                state = SessionState(call_id=call_sid, language=language)
                self._sessions[call_sid] = state
                self._last_transport_lang[call_sid] = language
            elif self._last_transport_lang.get(call_sid) != language:
                # Only an actual transport-language change may override M2's state.
                # A static Twilio lang value must not undo a verbal mid-call switch.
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
        output = (
            raw_result
            if isinstance(raw_result, TurnOutput)
            else TurnOutput.model_validate(raw_result)
        )

        # The controller may switch language after interpreting the utterance.
        # Keep ConversationRelay TTS aligned with that authoritative M2 state.
        session.language = state.language.value

        reply_chunks = [chunk.text for chunk in output.chunks if chunk.text]
        if not reply_chunks:
            yield _EMPTY_UTTERANCE_REPLY
            return

        # Defense-in-depth PII guardrail before yielding to ConversationRelay TTS
        if contains_prohibited_request(" ".join(reply_chunks)):
            LOGGER.warning("Blocked prohibited PII request in M2 reply")
            yield _FALLBACK_SAFE_REPLY
            return

        if output.proposed_action != "none":
            LOGGER.info("m2_proposed_action action=%s", output.proposed_action)

        # Preserve M2's validated ReplyChunk boundaries. VoiceRelayHandler performs
        # stale-turn checks before sending each chunk and emits the final sentinel.
        for chunk in reply_chunks:
            yield chunk
