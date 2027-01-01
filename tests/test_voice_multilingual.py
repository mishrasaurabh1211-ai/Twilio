"""Regression coverage for the live 64106 failure and relay diagnostics."""

import logging
from dataclasses import replace
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from app.agent.controller import DialogueController
from app.agent.provider import MockLLMProvider
from app.agent.tools import AgentToolkit
from app.agent.turn_adapter import M2TurnService
from app.config import Settings
from app.knowledge.loader import load_registry
from app.main import create_app
from app.voice.languages import AGENT_LOCALE_VOICES
from app.voice.twiml import build_inbound_twiml


@pytest.mark.parametrize("default_locale", ["en-US", "en-IN", "hi-IN", "bn-IN"])
def test_twiml_configures_every_agent_output_locale(default_locale, voice_settings):
    settings = replace(
        voice_settings,
        language=default_locale,
        voice=f"{default_locale}-Chirp3-HD-Aoede",
    )
    relay = ElementTree.fromstring(build_inbound_twiml(settings)).find(
        ".//ConversationRelay"
    )
    assert relay is not None
    assert relay.get("language") == default_locale
    assert relay.get("voice") == settings.voice
    assert relay.get("reportInputDuringAgentSpeech") == "any"
    children = relay.findall("Language")
    by_code = {child.get("code"): child for child in children}
    assert len(by_code) == len(children)
    assert default_locale not in by_code
    assert set(AGENT_LOCALE_VOICES) <= set(by_code) | {default_locale}
    for code, child in by_code.items():
        assert child.get("voice") == AGENT_LOCALE_VOICES[code]
        assert child.get("ttsProvider") == "Google"
        assert child.get("transcriptionProvider") == "Google"


def test_twiml_preserves_custom_initial_provider_and_voice(voice_settings):
    settings = replace(voice_settings, tts_provider="Amazon", voice="Joanna-Neural")
    relay = ElementTree.fromstring(build_inbound_twiml(settings)).find(
        ".//ConversationRelay"
    )
    assert relay.get("ttsProvider") == "Amazon"
    assert relay.get("voice") == "Joanna-Neural"
    assert all(child.get("ttsProvider") == "Google" for child in relay.findall("Language"))


def _agent_application(settings: Settings):
    registry = load_registry(allow_test_only=True)
    return create_app(
        settings=settings,
        turn_service=M2TurnService(
            DialogueController(
                toolkit=AgentToolkit(registry, allow_test_only=True),
                provider=MockLLMProvider(),
            )
        ),
    )


def _turn(ws, text, language):
    ws.send_json({"type": "prompt", "voicePrompt": text, "lang": language, "last": True})
    events = []
    for _ in range(100):
        event = ws.receive_json()
        events.append(event)
        if event.get("type") == "text" and event.get("last") is True:
            break
    else:
        pytest.fail("No final response event")
    assert any(event.get("token") for event in events)
    return events


def test_real_agent_switches_tts_and_stt_then_keeps_language(voice_settings):
    with TestClient(_agent_application(voice_settings)) as client:
        with client.websocket_connect("/voice/relay") as ws:
            ws.send_json({"type": "setup", "callSid": "CA-switch", "lang": "en-US"})
            # en-US input -> en-IN voice needs a configured TTS locale, not an
            # unnecessary switch of the caller's English speech recognition.
            english = _turn(ws, "Hello, can you help me?", "en-US")
            assert english[0]["type"] == "text"
            assert english[0]["lang"] == "en-IN"

            for utterance, original, target in (
                ("Please speak in Bengali", "en-US", "bn-IN"),
                ("Please speak in Hindi", "bn-IN", "hi-IN"),
                ("Please speak in English", "hi-IN", "en-IN"),
            ):
                switched = _turn(ws, utterance, original)
                assert switched[0] == {
                    "type": "language", "ttsLanguage": target,
                    "transcriptionLanguage": target,
                }
                assert switched[1]["lang"] == target
                followup = _turn(ws, "Tell me about pension schemes", target)
                assert followup[0]["type"] == "text"
                assert followup[0]["lang"] == target

        assert client.get("/ready").json()["active_sessions"] == 0


def test_three_consecutive_turns_and_diagnostics_do_not_log_spoken_text(
    voice_settings, caplog
):
    caplog.set_level(logging.INFO, logger="app.voice.handler")
    private_marker = "SYNTHETIC-PRIVATE-TEST-MARKER"
    with TestClient(_agent_application(voice_settings)) as client:
        with client.websocket_connect("/voice/relay") as ws:
            ws.send_json({"type": "setup", "callSid": "CA-diagnostic", "lang": "en-IN"})
            _turn(ws, f"Hello, can you help me? {private_marker}", "en-IN")
            _turn(ws, "Tell me about Atal Pension Yojana.", "en-IN")
            ws.send_json({
                "type": "error",
                "description": f"Error accepting tokens, code: 64106, tokens: {private_marker}",
            })
            _turn(ws, "What documents are required?", "en-IN")
        assert client.get("/ready").json()["active_sessions"] == 0
    assert "prompt_completed" in caplog.text
    assert "reply_started" in caplog.text
    assert "reply_sent" in caplog.text
    assert "code=64106" in caplog.text
    assert private_marker not in caplog.text


def test_native_script_language_switch_and_round_trip(voice_settings):
    with TestClient(_agent_application(voice_settings)) as client:
        with client.websocket_connect("/voice/relay") as ws:
            ws.send_json({"type": "setup", "callSid": "CA-native-switch", "lang": "en-US"})

            for utterance, original, target, expected_snippet in (
                ("বাংলায় বলুন", "en-US", "bn-IN", "বাংলায়"),
                ("हिंदी में बोलें", "bn-IN", "hi-IN", "हिंदी"),
                ("अंग्रेज़ी में बोलें", "hi-IN", "en-IN", "English"),
            ):
                switched = _turn(ws, utterance, original)
                assert switched[0] == {
                    "type": "language",
                    "ttsLanguage": target,
                    "transcriptionLanguage": target,
                }
                assert switched[1]["lang"] == target
                full_reply = "".join(e.get("token", "") for e in switched if e.get("type") == "text")
                assert expected_snippet in full_reply

        assert client.get("/ready").json()["active_sessions"] == 0
