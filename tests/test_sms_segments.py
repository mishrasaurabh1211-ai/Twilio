
import pytest

from app.messaging.segments import (
    detect_encoding,
    count_encoding_units,
    count_segments,
    analyze_sms,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Hello World", "GSM-7"),
        ("Price: 100€", "GSM-7"),
        ("नमस्ते", "Unicode"),
        ("নমস্কার", "Unicode"),
        ("Hello বাংলা", "Unicode"),
        ("😀", "Unicode"),
    ]
)
def test_detect_encoding(text, expected):
    assert detect_encoding(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", 0),
        ("Hello World", 11),
        ("^", 2),
        ("€", 2),
        ("A^B", 4),
        ("অ", 1),
        ("अ", 1),
        ("😀", 2),
    ]
)
def test_encoding_units(text, expected):
    assert count_encoding_units(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", 0),
        ("Hello World", 1),
        ("A" * 160, 1),
        ("A" * 161, 2),
        ("A" * 306, 2),
        ("A" * 307, 3),
        ("অ" * 70, 1),
        ("অ" * 71, 2),
        ("अ" * 134, 2),
        ("अ" * 135, 3),
        ("^" * 80, 1),
        ("^" * 81, 2),
        ("😀" * 35, 1),
        ("😀" * 36, 2),
    ]
)
def test_segment_count(text, expected):
    assert count_segments(text) == expected


def test_analyze_english_sms():
    result = analyze_sms("Hello World")

    assert result == {
        "encoding": "GSM-7",
        "characters": 11,
        "encoding_units": 11,
        "segments": 1,
    }


def test_analyze_unicode_sms():
    result = analyze_sms("অ" * 71)

    assert result == {
        "encoding": "Unicode",
        "characters": 71,
        "encoding_units": 71,
        "segments": 2,
    }


def test_analyze_emoji_sms():
    result = analyze_sms("😀")

    assert result == {
        "encoding": "Unicode",
        "characters": 1,
        "encoding_units": 2,
        "segments": 1,
    }
