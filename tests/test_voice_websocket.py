import asyncio
from collections.abc import AsyncIterator

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from app.agent.controller import DialogueController
from app.agent.provider import MockLLMProvider
from app.agent.tools import AgentToolkit
from app.agent.turn_adapter import M2TurnService
from app.config import Settings
from app.knowledge.loader import load_registry
from app.main import create_app
from app.sessions import CallSession


def test_echo_turn_over_websocket(voice_settings: Settings) -> None:
    with TestClient(create_app(settings=voice_settings)) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json(
                {"type": "setup", "callSid": "CA-test", "lang": "en-US"}
            )
            websocket.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "Tell me about scholarships",
                    "lang": "en-US",
                    "last": True,
                }
            )
            frames = []
            while True:
                msg = websocket.receive_json()
                frames.append(msg)
                if msg.get("last") is True:
                    break

    assert len(frames) >= 2
    assert frames[0]["type"] == "text"
    assert all(f["last"] is False for f in frames[:-1])
    assert frames[-1] == {"type": "text", "token": "", "last": True}


class SlowTurnService:
    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        del session
        yield f"start:{utterance}"
        await asyncio.sleep(5)
        yield f"stale:{utterance}"


def test_interrupt_cancels_stale_generation(voice_settings: Settings) -> None:
    app = create_app(settings=voice_settings, turn_service=SlowTurnService())
    with TestClient(app) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-cancel"})
            websocket.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "first",
                    "last": True,
                }
            )
            assert websocket.receive_json()["token"] == "start:first"
            websocket.send_json(
                {
                    "type": "interrupt",
                    "utteranceUntilInterrupt": "start",
                    "durationUntilInterruptMs": 100,
                }
            )
            websocket.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "second",
                    "last": True,
                }
            )
            assert websocket.receive_json()["token"] == "start:second"


def test_real_m2_controller_turn_over_websocket(voice_settings: Settings) -> None:
    registry = load_registry(allow_test_only=True)
    controller = DialogueController(
        toolkit=AgentToolkit(registry, allow_test_only=True),
        provider=MockLLMProvider(),
    )
    app = create_app(
        settings=voice_settings,
        turn_service=M2TurnService(controller=controller),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json(
                {"type": "setup", "callSid": "CA-real-m2", "lang": "en-IN"}
            )
            websocket.send_json(
                {
                    "type": "prompt",
                    "voicePrompt": "student grant",
                    "lang": "en-IN",
                    "last": True,
                }
            )
            reply = websocket.receive_json()
            last = websocket.receive_json()

    assert reply["type"] == "text"
    assert "age" in reply["token"].lower()
    assert reply["lang"] == "en-IN"
    assert last == {"type": "text", "token": "", "last": True}


class FailingTurnService:
    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        del session, utterance
        raise RuntimeError("provider unavailable")
        yield  # pragma: no cover


def test_turn_failure_returns_safe_message(voice_settings: Settings) -> None:
    app = create_app(settings=voice_settings, turn_service=FailingTurnService())
    with TestClient(app) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-fail"})
            websocket.send_json(
                {"type": "prompt", "voicePrompt": "help", "last": True}
            )
            reply = websocket.receive_json()
    assert reply["type"] == "text"
    assert reply["last"] is True
    assert "temporarily unavailable" in reply["token"]


def test_setup_is_required_before_prompt(voice_settings: Settings) -> None:
    with TestClient(create_app(settings=voice_settings)) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json(
                {"type": "prompt", "voicePrompt": "hello", "last": True}
            )
            message = websocket.receive()
    assert message["type"] == "websocket.close"
    assert message["code"] == 1003


def test_websocket_signature_is_required_and_validated() -> None:
    secure = Settings(
        environment="test",
        public_base_url="https://voice.example.test",
        twilio_auth_token="test-token",
        validate_signatures=True,
    )
    app = create_app(settings=secure)
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect("/voice/relay"):
                pass
        assert rejected.value.code == 1008

        signature = RequestValidator("test-token").compute_signature(
            "wss://voice.example.test/voice/relay", {}
        )
        with client.websocket_connect(
            "/voice/relay", headers={"X-Twilio-Signature": signature}
        ) as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-signed"})


class AsyncCleanupTurnService:
    def __init__(self) -> None:
        self.dropped: list[str] = []

    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        del session, utterance
        yield "ok"

    async def drop_session(self, call_sid: str) -> None:
        self.dropped.append(call_sid)


def test_disconnect_drops_agent_and_transport_sessions() -> None:
    settings = Settings(
        environment="test",
        public_base_url="https://voice.example.test",
        validate_signatures=False,
        max_concurrent_calls=1,
    )
    service = AsyncCleanupTurnService()
    app = create_app(settings=settings, turn_service=service)

    with TestClient(app) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-cleanup"})

        assert service.dropped == ["CA-cleanup"]
        assert client.get("/ready").json()["active_sessions"] == 0

        # A second connection proves the one-slot limiter was released.
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-after"})


class FailingSyncCleanupTurnService:
    async def stream_reply(
        self, session: CallSession, utterance: str
    ) -> AsyncIterator[str]:
        del session, utterance
        yield "ok"

    def drop_session(self, call_sid: str) -> None:
        del call_sid
        raise RuntimeError("cleanup failed")


def test_cleanup_failure_cannot_leak_concurrency_slot() -> None:
    settings = Settings(
        environment="test",
        public_base_url="https://voice.example.test",
        validate_signatures=False,
        max_concurrent_calls=1,
    )
    app = create_app(
        settings=settings,
        turn_service=FailingSyncCleanupTurnService(),
    )

    with TestClient(app) as client:
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-failing-drop"})

        assert client.get("/ready").json()["active_sessions"] == 0
        with client.websocket_connect("/voice/relay") as websocket:
            websocket.send_json({"type": "setup", "callSid": "CA-no-leak"})
