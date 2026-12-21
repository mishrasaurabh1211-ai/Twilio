GSM7_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅå"
    "Δ_ΦΓΛΩΠΨΣΘΞ"
    "ÆæßÉ"
    " !\"#¤%&'()*+,-./"
    "0123456789"
    ":;<=>?¡"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "ÄÖÑÜ§¿"
    "abcdefghijklmnopqrstuvwxyz"
    "äöñüà"
)

GSM7_EXTENDED = set("^{}\\[~]|€\f")


def detect_encoding(text: str) -> str:
    """Detect whether a message requires Unicode encoding."""
    for character in text:
        if character not in GSM7_BASIC and character not in GSM7_EXTENDED:
            return "Unicode"
    return "GSM-7"


def _character_units(character: str, encoding: str) -> int:
    if encoding == "GSM-7":
        return 2 if character in GSM7_EXTENDED else 1
    return len(character.encode("utf-16-le")) // 2


def count_encoding_units(text: str) -> int:
    """Count the encoding units required by a message."""
    encoding = detect_encoding(text)
    return sum(_character_units(character, encoding) for character in text)


def count_segments(text: str) -> int:
    """Estimate SMS segments without splitting multi-unit characters."""
    if not text:
        return 0

    encoding = detect_encoding(text)
    units = count_encoding_units(text)
    single_limit, multipart_limit = (160, 153) if encoding == "GSM-7" else (70, 67)

    if units <= single_limit:
        return 1

    segments = 1
    used_units = 0
    for character in text:
        character_units = _character_units(character, encoding)
        if used_units + character_units > multipart_limit:
            segments += 1
            used_units = 0
        used_units += character_units
    return segments


def analyze_sms(text: str) -> dict:
    """Return SMS encoding and segmentation information."""
    return {
        "encoding": detect_encoding(text),
        "characters": len(text),
        "encoding_units": count_encoding_units(text),
        "segments": count_segments(text),
    }
