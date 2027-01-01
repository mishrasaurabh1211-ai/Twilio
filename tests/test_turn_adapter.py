"""Contract and integration tests for the M2TurnService bridge adapter."""

from __future__ import annotations

import asyncio

from app.agent.controller import DialogueController
from app.agent.provider import MockLLMProvider
from app.agent.tools import AgentToolkit
from app.agent.turn_adapter import _FALLBACK_SAFE_REPLY, M2TurnService
from app.contracts import Language, ReplyChunk, SessionState, TurnOutput
from app.knowledge.loader import load_registry
from app.sessions import CallSession

_EXPECTED_EMPTY_PROMPT = "I did not hear a complete request. Please try again."


def _output(state: SessionState, *texts: str) -> TurnOutput:
    return TurnOutput(
        turn_id=state.turn_id,
        profile_revision=state.profile.revision,
        chunks=[
            ReplyChunk(
                text=text,
                turn_id=state.turn_id,
                last=index == len(texts) - 1,
            )
            for index, text in enumerate(texts)
        ],
    )


class _FakeController:
    """Typed stand-in matching DialogueController's real contract."""

    def __init__(self, reply_text: str | None = None) -> None:
        self.reply_text = reply_text
        self.handle_turn_calls: list[tuple[str, Language, str]] = []
        self.states: list[SessionState] = []
        self.state_ids: list[int] = []
        self.states: list[SessionState] = []

    def handle_turn(self, state: SessionState, utterance: str) -> TurnOutput:
        state.turn_id += 1
        self.states.append(state)
        self.state_ids.append(id(state))
        self.handle_turn_calls.append((state.call_id, state.language, utterance))
        text = self.reply_text or f"Turn {state.turn_id} in {state.language.value}."
        return _output(state, text)


class _LanguageSwitchController:
    """Simulates M2 detecting a verbal language switch on the first turn."""

    def __init__(self) -> None:
        self.seen_languages: list[Language] = []

    def handle_turn(self, state: SessionState, utterance: str) -> TurnOutput:
        del utterance
        self.seen_languages.append(state.language)
        state.turn_id += 1
        if state.turn_id == 1:
            state.language = Language.BN
        return _output(state, f"Language {state.language.value}")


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
    assert controller.states[0] is controller.states[1]
    assert controller.handle_turn_calls[0][:2] == ("CA_REUSE", Language.EN)


def test_transport_language_switching_en_hi_bn_updates_state() -> None:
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


def test_static_transport_language_does_not_undo_verbal_switch() -> None:
    controller = _LanguageSwitchController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_VERBAL_LANG", language="en-US")

    first = "".join(_collect_chunks(service, session, "Please speak Bangla"))
    assert first == "Language bn-IN"
    assert session.language == "bn-IN"

    # A statically configured Twilio prompt can continue reporting en-US.
    session.language = "en-US"
    second = "".join(_collect_chunks(service, session, "Amar boyosh 22"))

    assert second == "Language bn-IN"
    assert controller.seen_languages == [Language.EN, Language.BN]
    assert session.language == "bn-IN"


def test_empty_input_returns_prompt_without_calling_controller() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_EMPTY", language="en-US")

    assert _collect_chunks(service, session, "") == [_EXPECTED_EMPTY_PROMPT]
    assert _collect_chunks(service, session, "   \t\n  ") == [
        _EXPECTED_EMPTY_PROMPT
    ]
    assert controller.handle_turn_calls == []


def test_pii_guardrail_blocks_prohibited_request(monkeypatch) -> None:
    controller = _FakeController(reply_text="Please share your bank account number.")
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_PII", language="en-US")

    monkeypatch.setattr(
        "app.agent.turn_adapter.contains_prohibited_request",
        lambda text: "bank account" in text.lower(),
    )

    assert _collect_chunks(service, session, "What do you need?") == [
        _FALLBACK_SAFE_REPLY
    ]


def test_drop_session_clears_state_and_recreates_on_next_turn() -> None:
    controller = _FakeController()
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_DROP", language="en-US")

    assert "".join(_collect_chunks(service, session, "First")) == (
        f"Turn 1 in {Language.EN.value}."
    )

    asyncio.run(service.drop_session("CA_DROP"))
    asyncio.run(service.drop_session("CA_MISSING"))

    assert "".join(_collect_chunks(service, session, "After drop")) == (
        f"Turn 1 in {Language.EN.value}."
    )
    assert controller.states[0] is not controller.states[1]


def test_preserves_real_turn_output_chunk_boundaries() -> None:
    class MultiChunkController:
        def handle_turn(self, state: SessionState, utterance: str) -> TurnOutput:
            del utterance
            state.turn_id += 1
            return _output(state, "First sentence. ", "Second sentence.")

    service = M2TurnService(controller=MultiChunkController())
    session = CallSession(call_sid="CA_CHUNKS", language="en-IN")

    assert _collect_chunks(service, session, "Tell me more") == [
        "First sentence. ",
        "Second sentence.",
    ]


def test_real_dialogue_controller_round_trip() -> None:
    registry = load_registry(allow_test_only=True)
    controller = DialogueController(
        toolkit=AgentToolkit(registry, allow_test_only=True),
        provider=MockLLMProvider(),
    )
    service = M2TurnService(controller=controller)
    session = CallSession(call_sid="CA_REAL", language="en-IN")

    reply = "".join(_collect_chunks(service, session, "student grant"))

    assert "age" in reply.lower()
    assert service._sessions["CA_REAL"].call_id == "CA_REAL"
    assert service._sessions["CA_REAL"].turn_id == 1
