"""TwiML construction for the inbound voice route."""

from twilio.twiml.voice_response import Connect, VoiceResponse

from app.config import Settings


def build_inbound_twiml(settings: Settings) -> str:
    """Connect an answered call to the relay WebSocket."""

    response = VoiceResponse()
    connect = Connect()
    connect.conversation_relay(
        url=settings.websocket_url("/voice/relay"),
        welcomeGreeting=settings.welcome_greeting,
        language=settings.language,
        ttsProvider=settings.tts_provider,
        transcriptionProvider=settings.transcription_provider,
        voice=settings.voice,
        interruptible="any",
        interruptSensitivity="medium",
        speechTimeout="auto",
    )
    response.append(connect)
    return str(response)
