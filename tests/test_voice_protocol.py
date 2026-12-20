import pytest

from app.voice.protocol import ProtocolError, completed_prompt, parse_event


def test_completed_prompt() -> None:
    event = parse_event(
        '{"type":"prompt","voicePrompt":"I need a scholarship","lang":"en-IN","last":true}'
    )
    assert completed_prompt(event) == ("I need a scholarship", "en-IN")


def test_partial_prompt_is_not_processed() -> None:
    event = parse_event(
        '{"type":"prompt","voicePrompt":"I need","last":false}'
    )
    assert completed_prompt(event) is None


@pytest.mark.parametrize("raw", ["not-json", "[]", "{}", '{"type": 3}'])
def test_invalid_events_are_rejected(raw: str) -> None:
    with pytest.raises(ProtocolError):
        parse_event(raw)


def test_completed_prompt_requires_text() -> None:
    event = parse_event('{"type":"prompt","voicePrompt":3,"last":true}')
    with pytest.raises(ProtocolError):
        completed_prompt(event)
