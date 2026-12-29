"""TwiML construction for the inbound voice route."""

from twilio.twiml.voice_response import Connect, VoiceResponse

from app.config import Settings
from app.voice.languages import AGENT_LOCALE_VOICES


def build_inbound_twiml(settings: Settings) -> str:
    """Connect an answered call to the relay WebSocket."""

    response = VoiceResponse()
    connect = Connect()
    relay = connect.conversation_relay(
        url=settings.websocket_url("/voice/relay"),
        welcomeGreeting=settings.welcome_greeting,
        language=settings.language,
        ttsProvider=settings.tts_provider,
        transcriptionProvider=settings.transcription_provider,
        voice=settings.voice,
        interruptible="any",
        interruptSensitivity="medium",
        speechTimeout="auto",
        # Twilio may otherwise suppress caller prompts during agent speech.
        report_input_during_agent_speech="any",
    )
    # M2 emits canonical en-IN, hi-IN and bn-IN text tokens. A token for a
    # locale without TTS settings is rejected by Twilio (error 64106).
    # Preserve the operator's existing default locale/provider/voice and
    # explicitly register the other agent locales with compatible Google voices.
    for code, voice in AGENT_LOCALE_VOICES.items():
        if code.lower() != settings.language.lower():
            relay.language(
                code=code,
                tts_provider="Google",
                voice=voice,
                transcription_provider="Google",
            )
    response.append(connect)
    return str(response)
