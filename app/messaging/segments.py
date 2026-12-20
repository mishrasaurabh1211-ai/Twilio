
from math import ceil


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
        if (
            character not in GSM7_BASIC
            and character not in GSM7_EXTENDED
        ):
            return "Unicode"

    return "GSM-7"


def count_encoding_units(text: str) -> int:
    """Count the encoding units required by a message."""

    if detect_encoding(text) == "GSM-7":
        return sum(
            2 if character in GSM7_EXTENDED else 1
            for character in text
        )

    return len(text.encode("utf-16-le")) // 2


def count_segments(text: str) -> int:
    """Estimate the number of SMS segments."""

    if not text:
        return 0

    encoding = detect_encoding(text)
    units = count_encoding_units(text)

    if encoding == "GSM-7":
        single_limit = 160
        multipart_limit = 153
    else:
        single_limit = 70
        multipart_limit = 67

    if units <= single_limit:
        return 1

    return ceil(units / multipart_limit)


def analyze_sms(text: str) -> dict:
    """Return SMS encoding and segmentation information."""

    return {
        "encoding": detect_encoding(text),
        "characters": len(text),
        "encoding_units": count_encoding_units(text),
        "segments": count_segments(text),
    }
