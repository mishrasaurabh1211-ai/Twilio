from app.eligibility.evaluator import evaluate
from app.eligibility.planner import build_plan
from app.knowledge.loader import get_scheme, load_registry
from app.knowledge.search import search_schemes


def test_production_loader_skips_test_only():
    reg = load_registry(allow_test_only=False)
    assert "demo_scheme_v1" not in reg


def test_get_scheme_not_found():
    reg = load_registry(allow_test_only=True)
    res = get_scheme("nonexistent_scheme", reg)
    assert res["ok"] is False
    assert res["error_code"] == "SCHEME_NOT_FOUND"


def test_search_schemes_by_alias_and_empty_fallback():
    reg = load_registry(allow_test_only=True)
    res = search_schemes("student grant", reg)
    assert res["ok"] is True
    assert res["needs_clarification"] is False
    assert res["candidates"][0]["scheme_id"] == "demo_scheme_v1"

    empty = search_schemes("zzznomatch", reg)
    assert empty["candidates"] == []
    assert empty["needs_clarification"] is True


def test_build_plan_generates_revision():
    reg = load_registry(allow_test_only=True)
    assessment = evaluate(
        "demo_scheme_v1",
        {"age": 20, "student": True},
        reg,
        allow_test_only=True,
    )
    plan = build_plan([assessment], reg)
    assert plan["ok"] is True
    assert len(plan["plan_revision"]) == 12
    assert len(plan["actionable_schemes"]) == 1
    assert plan["actionable_schemes"][0]["scheme_id"] == "demo_scheme_v1"
