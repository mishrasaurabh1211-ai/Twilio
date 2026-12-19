import pytest

from app.eligibility.evaluator import evaluate
from app.knowledge.loader import SchemeRecord, load_registry


def _make_scheme(eligibility: dict, verification_status: str = "verified") -> dict:
    record = SchemeRecord.model_validate(
        {
            "id": "test_scheme",
            "version": "1",
            "jurisdiction": "central",
            "category": "welfare",
            "localized_names": {"en": "Test Scheme"},
            "benefits_summary": "Unit test fixture.",
            "verification_status": verification_status,
            "application_status": "open",
            "eligibility": eligibility,
            "sources": [
                {
                    "ref_id": "src-1",
                    "title": "Fixture",
                    "url": "https://example.gov.in",
                }
            ],
        }
    )
    return {record.id: record}


def test_demo_scheme_all_true():
    reg = load_registry(allow_test_only=True)
    res = evaluate(
        "demo_scheme_v1",
        {"age": 18, "student": True},
        reg,
        allow_test_only=True,
    )
    assert res["ok"] is True
    assert res["verdict"] == "potentially_eligible"
    assert res["missing_fields"] == []
    assert res["exclusions"] == []


def test_demo_scheme_boundary_fail():
    reg = load_registry(allow_test_only=True)
    res = evaluate(
        "demo_scheme_v1",
        {"age": 17, "student": True},
        reg,
        allow_test_only=True,
    )
    assert res["verdict"] == "appears_ineligible"
    assert "r1" in res["exclusions"]


def test_demo_scheme_missing_value_is_unknown_not_false():
    reg = load_registry(allow_test_only=True)
    res = evaluate(
        "demo_scheme_v1",
        {"age": 20},
        reg,
        allow_test_only=True,
    )
    assert res["verdict"] == "more_information_needed"
    assert res["missing_fields"] == ["student"]


def test_and_short_circuits_false_over_unknown():
    reg = load_registry(allow_test_only=True)
    res = evaluate(
        "demo_scheme_v1",
        {"age": 15},  # r1 is F, r2 is U -> AND must be F
        reg,
        allow_test_only=True,
    )
    assert res["verdict"] == "appears_ineligible"


def test_or_and_not_logic():
    reg = _make_scheme(
        {
            "all": [
                {
                    "any": [
                        {"id": "r1", "field": "bpl_card", "op": "eq", "value": True, "evidence_ref": "src-1"},
                        {"id": "r2", "field": "annual_family_income", "op": "lte", "value": 100000, "evidence_ref": "src-1"},
                    ]
                },
                {
                    "not": {
                        "id": "r3",
                        "field": "student",
                        "op": "eq",
                        "value": True,
                        "evidence_ref": "src-1",
                    }
                },
            ]
        }
    )
    # bpl_card unknown, income <= 100k -> OR is T; student is False -> NOT is T -> overall T
    res = evaluate("test_scheme", {"annual_family_income": 100000, "student": False}, reg)
    assert res["verdict"] == "potentially_eligible"

    # student is True -> NOT is F -> overall F
    res_fail = evaluate("test_scheme", {"bpl_card": True, "student": True}, reg)
    assert res_fail["verdict"] == "appears_ineligible"

    assert res["exclusions"] == []



def test_unverified_scheme_returns_undetermined():
    reg = _make_scheme(
        {"id": "r1", "field": "age", "op": "gte", "value": 18, "evidence_ref": "src-1"},
        verification_status="unverified",
    )
    res = evaluate("test_scheme", {"age": 25}, reg)
    assert res["verdict"] == "undetermined"
