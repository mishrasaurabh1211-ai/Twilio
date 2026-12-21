from datetime import date

import pytest

from app.contracts import ActionPlanResult, Language
from app.messaging.formatter import format_sms as _format_sms, SAFETY


def format_sms(plan, language=Language.EN):
    return _format_sms(plan, language, as_of=date(2026, 12, 21))


def create_sample_plan():
    """Create fictional scheme data for testing."""

    return ActionPlanResult.model_validate({
        "ok": True,
        "plan_revision": "test_revision",
        "disclaimer": (
            "Preliminary guidance only; "
            "not an official government approval."
        ),
        "actionable_schemes": [
            {
                "scheme_id": "example_scholarship",
                "rule_version": "1.0",
                "localized_names": {
                    "en": "Example Scholarship",
                    "hi": "उदाहरण छात्रवृत्ति",
                    "bn": "উদাহরণ বৃত্তি"
                },
                "application_status": "open",
                "deadline": "2027-01-31",
                "application_link": "https://example.gov.in/",
                "documents": {
                    "mandatory": [
                        "Aadhaar Card",
                        "Income Certificate"
                    ],
                    "optional": ["Bank Passbook"]
                },
                "offline_steps": [
                    {
                        "office_type": "Block Office",
                        "jurisdiction": "Local block",
                        "procedure": "Submit required documents."
                    }
                ],
                "sources": []
            }
        ],
        "follow_up_needed": []
    })


def test_complete_plan():
    plan = create_sample_plan()
    sms = format_sms(plan)

    assert "Haq Mera AI" in sms
    assert "You may be eligible" in sms
    assert "Example Scholarship" in sms
    assert "Application status: Open" in sms
    assert "Deadline: 2027-01-31" in sms
    assert "Required documents: Aadhaar Card, Income Certificate" in sms
    assert "Optional documents: Bank Passbook" in sms
    assert "https://example.gov.in/" in sms
    assert "Block Office" in sms
    assert "Local block" in sms
    assert "Submit required documents." in sms
    assert plan.disclaimer in sms


def test_missing_optional_information():
    plan = create_sample_plan()
    scheme = plan.actionable_schemes[0]

    scheme.deadline = None
    scheme.application_link = None
    scheme.documents.mandatory = []
    scheme.documents.optional = []
    scheme.offline_steps = []

    sms = format_sms(plan)

    assert "Deadline:" not in sms
    assert "Application link:" not in sms
    assert "Required documents:" not in sms
    assert "Optional documents:" not in sms
    assert "Offline application:" not in sms
    assert "None" not in sms


def test_multiple_schemes():
    plan = create_sample_plan()

    second_scheme = plan.actionable_schemes[0].model_copy(
        deep=True
    )

    second_scheme.scheme_id = "example_pension"
    second_scheme.localized_names = {
        "en": "Example Pension"
    }

    plan.actionable_schemes.append(second_scheme)

    sms = format_sms(plan)

    assert "1. Example Scholarship" in sms
    assert "2. Example Pension" in sms


def test_missing_english_name():
    plan = create_sample_plan()
    plan.actionable_schemes[0].localized_names = {}

    sms = format_sms(plan)

    assert "example_scholarship" in sms


def test_empty_plan():
    plan = create_sample_plan()
    plan.actionable_schemes = []

    with pytest.raises(
        ValueError,
        match="No actionable schemes available"
    ):
        format_sms(plan)


def test_unsuccessful_plan():
    plan = create_sample_plan()
    plan.ok = False

    with pytest.raises(
        ValueError,
        match="Cannot format an unsuccessful action plan"
    ):
        format_sms(plan)


def test_unsupported_language():
    plan = create_sample_plan()

    with pytest.raises(ValueError, match="Unsupported SMS language"):
        format_sms(plan, "fr-FR")

def test_deterministic_formatting():
    plan = create_sample_plan()

    assert format_sms(plan) == format_sms(plan)

def test_hindi_formatting():
    plan = create_sample_plan()
    sms = format_sms(plan, Language.HI)

    assert "उदाहरण छात्रवृत्ति" in sms
    assert "आवेदन की स्थिति: आवेदन खुले हैं" in sms
    assert "आवश्यक दस्तावेज़" in sms
    assert "अंतिम तिथि: 2027-01-31" in sms
    assert "https://example.gov.in/" in sms
    assert "आधिकारिक सरकारी स्वीकृति नहीं" in sms


def test_bengali_formatting():
    plan = create_sample_plan()
    sms = format_sms(plan, Language.BN)

    assert "উদাহরণ বৃত্তি" in sms
    assert "আবেদনের অবস্থা: আবেদন চলছে" in sms
    assert "প্রয়োজনীয় নথি" in sms
    assert "শেষ তারিখ: 2027-01-31" in sms
    assert "https://example.gov.in/" in sms
    assert "সরকারি অনুমোদন নয়" in sms


def test_localized_name_fallback():
    plan = create_sample_plan()

    plan.actionable_schemes[0].localized_names = {
        "en": "Example Scholarship"
    }

    assert "Example Scholarship" in format_sms(plan, Language.HI)
    assert "Example Scholarship" in format_sms(plan, Language.BN)


def test_dynamic_data_preserved():
    plan = create_sample_plan()

    for language in [Language.EN, Language.HI, Language.BN]:
        sms = format_sms(plan, language)

        assert "Aadhaar Card" in sms
        assert "Income Certificate" in sms
        assert "Submit required documents." in sms
        assert "https://example.gov.in/" in sms


def test_custom_disclaimer_preserved():
    plan = create_sample_plan()
    plan.disclaimer = "Additional verification is required."

    for language in [Language.EN, Language.HI, Language.BN]:
        assert plan.disclaimer in format_sms(plan, language)


@pytest.mark.parametrize(
    "language, expected",
    [
        (Language.EN, "Application status: Closed"),
        (Language.HI, "आवेदन की स्थिति: आवेदन बंद हैं"),
        (Language.BN, "আবেদনের অবস্থা: আবেদন বন্ধ"),
    ]
)
def test_closed_status_translation(language, expected):
    plan = create_sample_plan()
    plan.actionable_schemes[0].application_status = "closed"

    assert expected in format_sms(plan, language)

@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("status, deadline, condition", [
    ("open", "2027-01-31", "confirm"),
    ("rolling", None, "confirm"),
    ("closed", "2027-01-31", "closed"),
    ("unknown", None, "unknown"),
    ("open", "2026-12-20", "expired"),
    ("rolling", "2026-12-20", "expired"),
    ("open", "2026-12-21", "confirm"),
    ("open", "2027-02-30", "invalid"),
    ("open", "Not announced", "invalid"),
])
def test_application_safety(language, status, deadline, condition):
    plan = create_sample_plan()
    scheme = plan.actionable_schemes[0]
    scheme.application_status = status
    scheme.deadline = deadline
    before = plan.model_dump()
    sms = format_sms(plan, language)
    assert SAFETY[language][condition] in sms
    assert ("Submit required documents." in sms) == (condition == "confirm")
    assert "Aadhaar Card" in sms
    assert "https://example.gov.in/" in sms
    if condition != "confirm":
        assert SAFETY[language]["link"] in sms
        assert SAFETY[language]["mandatory"] in sms
    assert plan.model_dump() == before



@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("status,deadline,condition", [
    ("open", "2027-01-31", "confirm"),
    ("rolling", None, "confirm"),
    ("closed", None, "closed"),
    ("unknown", None, "unknown"),
    ("open", "2026-12-20", "expired"),
    ("open", "invalid", "invalid"),
])
def test_compact_safety(language, status, deadline, condition):
    from app.messaging.formatter import COMPACT_LABELS, TRANSLATIONS
    plan = create_sample_plan()
    scheme = plan.actionable_schemes[0]
    scheme.application_status = status
    scheme.deadline = deadline
    before = plan.model_dump()
    sms = _format_sms(plan, language, as_of=date(2026, 12, 21), compact=True)
    assert SAFETY[language][condition] in sms
    assert TRANSLATIONS[language]["statuses"][status] in sms
    assert scheme.localized_names[TRANSLATIONS[language]["code"]] in sms
    assert "Aadhaar Card" in sms and "Income Certificate" in sms
    assert "Bank Passbook" not in sms
    assert COMPACT_LABELS[language]["omitted"] in sms
    assert scheme.application_link in sms
    assert TRANSLATIONS[language]["disclaimer"] in sms
    assert ("Submit required documents." in sms) == (condition == "confirm")
    if deadline:
        assert deadline in sms
    if condition != "confirm":
        assert COMPACT_LABELS[language]["reference_link"] in sms
        assert COMPACT_LABELS[language]["reference_docs"] in sms
    assert plan.model_dump() == before


@pytest.mark.parametrize("language", list(Language))
def test_compact_preserves_custom_disclaimer(language):
    plan = create_sample_plan()
    plan.disclaimer = "Additional verification is required."
    assert plan.disclaimer in _format_sms(plan, language, compact=True, as_of=date(2026, 12, 21))


def test_compact_multiple_schemes():
    plan = create_sample_plan()
    second = plan.actionable_schemes[0].model_copy(deep=True)
    second.localized_names = {"en": "Example Pension"}
    plan.actionable_schemes.append(second)
    sms = _format_sms(plan, compact=True, as_of=date(2026, 12, 21))
    assert "1. Example Scholarship" in sms
    assert "2. Example Pension" in sms
