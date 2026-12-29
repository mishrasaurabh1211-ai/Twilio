"""ConversationRelay locales emitted by the M2 dialogue controller."""

AGENT_LOCALE_VOICES = {
    "en-IN": "en-IN-Chirp3-HD-Aoede",
    "hi-IN": "hi-IN-Chirp3-HD-Aoede",
    "bn-IN": "bn-IN-Chirp3-HD-Aoede",
}


def primary_language(locale: str) -> str:
    """Compare languages without forcing callers to change English accents."""
    return locale.split("-", 1)[0].lower()
