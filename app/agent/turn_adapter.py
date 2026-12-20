"""M2 dialogue-controller adapter implementing M1's TurnService protocol."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, Dict

from app.contracts import Language
from app.prompts.policy import contains_prohibited_request
from app.sessions import CallSession

_FALLBACK_SAFE_REPLY = (
    "I cannot ask for sensitive personal numbers like bank or ID details. "
    "Let us continue with your basic eligibility details instead."
)


def _normalize_language(raw_lang: str) -> Language:
    code = (raw_lang or "en").lower().split("-")[0]
    if code == "hi":
        return Language.HI
    if code == "bn":
        return Language.BN
    return Language.EN


class M2TurnService:
    """Bridges Twilio ConversationRelay turns to the M2 dialogue controller."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller
        self._sessions: Dict[str, Any] = {}
        self._lock = asyncio.Lock()

    async def _get_or_create_state(self, call_sid: str, language: Language) -> Any:
        async with self._lock:
            state = self._sessions.get(call_sid)
            if state is None:
                # Replace with your controller's actual session factory
                state = self.controller.new_session(session_id=call_sid, language=language)
                self._sessions[call_sid] = state
            else:
                state.language = language
            return state

    def drop_session(self, call_sid: str) -> None:
        """Optional cleanup hook if you want to clear state on disconnect."""
        self._sessions.pop(call_sid, None)

    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        clean = " ".join(utterance.split())
        if not clean:
            yield "I did not hear a complete request. Please try again."
            return

        language = _normalize_language(session.language)
        state = await self._get_or_create_state(session.call_sid, language)

        # Run synchronous M2 logic off the event loop so Twilio pings & barge-in stay responsive
        reply_text: str = await asyncio.to_thread(
            self.controller.handle_turn, state, clean
        )

        # Defense-in-depth PII guardrail before yielding to ConversationRelay TTS
        if contains_prohibited_request(reply_text):
            yield _FALLBACK_SAFE_REPLY
            return

        # Yield sentence-sized or full reply cleanly; VoiceRelayHandler checks is_current() per chunk
        yield reply_text
