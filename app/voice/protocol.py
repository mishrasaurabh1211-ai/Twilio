"""Validated subset of ConversationRelay WebSocket events."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any


class ProtocolError(ValueError):
    """Raised when an incoming transport event is malformed."""


@dataclass(frozen=True, slots=True)
class RelayEvent:
    type: str
    payload: dict[str, Any]


def parse_event(raw: str) -> RelayEvent:
    """Parse one JSON object and require a string event type."""

    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ProtocolError("ConversationRelay event is not valid JSON") from error
    if not isinstance(value, dict):
        raise ProtocolError("ConversationRelay event must be a JSON object")
    event_type = value.get("type")
    if not isinstance(event_type, str) or not event_type:
        raise ProtocolError("ConversationRelay event requires a string type")
    return RelayEvent(type=event_type, payload=value)


def completed_prompt(event: RelayEvent) -> tuple[str, str] | None:
    """Return utterance and language only for a completed prompt event."""

    if event.type != "prompt" or event.payload.get("last") is not True:
        return None
    utterance = event.payload.get("voicePrompt")
    if not isinstance(utterance, str):
        raise ProtocolError("Completed prompt requires voicePrompt text")
    language = event.payload.get("lang", "")
    return utterance, language if isinstance(language, str) else ""
