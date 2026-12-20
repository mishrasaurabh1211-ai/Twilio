"""Stable M1-to-M2 turn-service contract."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from app.sessions import CallSession


class TurnService(Protocol):
    """Stream validated response text for one completed caller turn."""

    def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        """Yield text chunks and remain cancellation-safe."""


class EchoTurnService:
    """Feasibility adapter used before M2's controller is integrated."""

    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        del session
        clean = " ".join(utterance.split())
        if not clean:
            yield "I did not hear a complete request. Please try again."
            return
        yield "I heard you. "
        yield (
            "The secure voice connection is working, and the conversational "
            "guidance module will handle this request next."
        )
