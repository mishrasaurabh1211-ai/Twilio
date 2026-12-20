import pytest

from app.messaging.segments import (
    detect_encoding,
    count_encoding_units,
    count_segments,
    analyze_sms,
)


@pytest.mark.parametrize("text, expected", [
    ("Hello World", "GSM-7"),
    ("Price: 100€", "GSM-7"),
    ("नमस्ते", "Unicode"),
    ("নমস্কার", "Unicode"),
    ("Hello বাংলা", "Unicode"),
    ("😀", "Unicode"),
])
def test_detect_encoding(text, expected):
    assert detect_encoding(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("", 0), ("Hello World", 11), ("^", 2), ("€", 2),
    ("A^B", 4), ("অ", 1), ("अ", 1), ("😀", 2),
])
def test_encoding_units(text, expected):
    assert count_encoding_units(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("", 0), ("Hello World", 1),
    ("A" * 160, 1), ("A" * 161, 2),
    ("A" * 306, 2), ("A" * 307, 3),
    ("অ" * 70, 1), ("অ" * 71, 2),
    ("अ" * 134, 2), ("अ" * 135, 3),
    ("^" * 80, 1), ("^" * 81, 2),
    ("😀" * 35, 1), ("😀" * 36, 2),
])
def test_segment_count(text, expected):
    assert count_segments(text) == expected


def test_analyze_english_sms():
    assert analyze_sms("Hello World") == {
        "encoding": "GSM-7", "characters": 11,
        "encoding_units": 11, "segments": 1,
    }


def test_analyze_unicode_sms():
    assert analyze_sms("অ" * 71) == {
        "encoding": "Unicode", "characters": 71,
        "encoding_units": 71, "segments": 2,
    }


def test_analyze_emoji_sms():
    assert analyze_sms("😀") == {
        "encoding": "Unicode", "characters": 1,
        "encoding_units": 2, "segments": 1,
    }


@pytest.mark.parametrize("text, expected", [
    ("^" * 152, 2), ("^" * 153, 3),
    ("€" * 228, 3), ("€" * 229, 4),
    ("😀" * 66, 2), ("😀" * 67, 3),
    ("😀" * 99, 3), ("😀" * 100, 4),
    ("A" * 152 + "^" + "A" * 152, 3),
    ("A" * 151 + "^" + "A" * 153, 2),
    ("অ" * 66 + "😀" + "অ" * 66, 3),
    ("অ" * 65 + "😀" + "অ" * 67, 2),
    ("^" * 133 + "অ", 2),
    ("^" * 134 + "অ", 3),
])
def test_character_aware_boundaries(text, expected):
    assert count_segments(text) == expected


@pytest.mark.parametrize("character, encoding, count, units", [
    ("^", "GSM-7", 153, 306),
    ("😀", "Unicode", 67, 134),
])
def test_boundary_analysis(character, encoding, count, units):
    assert analyze_sms(character * count) == {
        "encoding": encoding, "characters": count,
        "encoding_units": units, "segments": 3,
    }
