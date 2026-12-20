"""Unit tests for the M2TurnService bridge adapter."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.agent.turn_adapter import _FALLBACK_SAFE_REPLY, M2TurnService
from app.contracts import Language
from app.sessions import CallSession

_EXPECTED_EMPTY_PROMPT = "I did not hear a complete request. Please try again."


class _FakeController:
    """Minimal stand-in for the M2 dialogue controller."""

    def __init__(self, reply_text: str | None = None) -> None:
        self.reply_text = reply_text
        self.new_session_calls: list[tuple[str, Language]] = []
        self.handle_turn_calls: list[tuple[str, Language, str]] = []

    def new_session(self, session_id: str, language: Language) -> SimpleNamespace:
        self.new_session_calls.append((session_id, language))
        return SimpleNamespace(session_id=session_id, language=language, turns=0)

    def handle_turn(self, state: SimpleNamespace, utterance: str) -> str:
        state.turns += 1
        self.handle_turn_calls.append((state.session_id, state.language, utterance))
        if self.reply_text is not None:
            return self.reply_text
        return f"Turn {state.turns} in {state.language.value}."


class _TurnOutputController:
    """Stand-in matching DialogueController: no new_session(), returns TurnOutput-like object."""

    def __init__(self, reply_text: str) -> None:
        self.reply_text = reply_text
        self.handle_turn_calls: list[tuple[str, Language, str]] = []

    def handle_turn(self, state: SimpleNamespace, utterance: str) -> SimpleNamespace:
        self.handle_turn_calls.append((state.session_id, state.language, utterance))
        return SimpleNamespace(reply_text=self.reply_text)


def _collect_chunks(
    service: M2TurnService, session: CallSession, utterance: str
) -> list[str]:
    async def _run() -> list[str]:
        return [chunk async for chunk in service.stream_reply(session, utterance)]

    return asyncio.run(_run())


def test_session_created_once_and_reused_per_call_sid() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_REUSE", language="en-US")

    out1 = "".join(_collect_chunks(service, session, "Hello"))
    out2 = "".join(_collect_chunks(service, session, "Next question"))

    assert out1 == f"Turn 1 in {Language.EN.value}."
    assert out2 == f"Turn 2 in {Language.EN.value}."
    assert len(controller.new_session_calls) == 1
    assert controller.new_session_calls[0] == ("CA_REUSE", Language.EN)


def test_language_switching_en_hi_bn_updates_state() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_LANG", language="en-IN")

    out_en = "".join(_collect_chunks(service, session, "Check eligibility"))
    session.language = "hi-IN"
    out_hi = "".join(_collect_chunks(service, session, "Meri umar 22 hai"))
    session.language = "bn-IN"
    out_bn = "".join(_collect_chunks(service, session, "Amar boyosh 22"))

    assert out_en == f"Turn 1 in {Language.EN.value}."
    assert out_hi == f"Turn 2 in {Language.HI.value}."
    assert out_bn == f"Turn 3 in {Language.BN.value}."
    assert [lang for _, lang, _ in controller.handle_turn_calls] == [
        Language.EN,
        Language.HI,
        Language.BN,
    ]


def test_empty_and_whitespace_utterance_returns_prompt_without_calling_controller() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_EMPTY", language="en-US")

    chunks_empty = _collect_chunks(service, session, "")
    chunks_spaces = _collect_chunks(service, session, "   \t\n  ")

    assert chunks_empty == [_EXPECTED_EMPTY_PROMPT]
    assert chunks_spaces == [_EXPECTED_EMPTY_PROMPT]
    assert controller.new_session_calls == []
    assert controller.handle_turn_calls == []


def test_pii_guardrail_blocks_prohibited_request(monkeypatch) -> None:
    controller = _FakeController(reply_text="Please share your bank account number.")
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_PII", language="en-US")

    monkeypatch.setattr(
        "app.agent.turn_adapter.contains_prohibited_request",
        lambda text: "bank account" in text.lower(),
    )

    chunks = _collect_chunks(service, session, "What do you need?")

    assert chunks == [_FALLBACK_SAFE_REPLY]


def test_drop_session_clears_state_and_recreates_on_next_turn() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_DROP", language="en-US")

    out1 = "".join(_collect_chunks(service, session, "First"))
    assert out1 == f"Turn 1 in {Language.EN.value}."

    asyncio.run(service.drop_session("CA_DROP"))
    # Dropping a non-existent session should be a safe no-op
    asyncio.run(service.drop_session("CA_MISSING"))

    out2 = "".join(_collect_chunks(service, session, "After drop"))
    assert out2 == f"Turn 1 in {Language.EN.value}."
    assert len(controller.new_session_calls) == 2


def test_controller_without_new_session_unwraps_turn_output() -> None:
    controller = _TurnOutputController(reply_text="You may qualify for Kanyashree.")
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_NO_FACTORY", language="en-IN")

    out = "".join(_collect_chunks(service, session, "Tell me about Kanyashree"))

    assert out == "You may qualify for Kanyashree."
    assert controller.handle_turn_calls == [
        ("CA_NO_FACTORY", Language.EN, "Tell me about Kanyashree")
    ]
