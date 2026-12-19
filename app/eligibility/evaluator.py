from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Set, Tuple

from app.knowledge.loader import AtomicRule, RuleGroup, RuleNode, SchemeRecord

TriBool = Literal["T", "F", "U"]
Verdict = Literal[
    "potentially_eligible",
    "appears_ineligible",
    "more_information_needed",
    "undetermined",
]

_VERDICT_MAP: Dict[TriBool, Verdict] = {
    "T": "potentially_eligible",
    "F": "appears_ineligible",
    "U": "more_information_needed",
}


def _compare(actual: Any, op: str, expected: Any) -> TriBool:
    """Evaluate a single atomic comparison using three-valued logic."""
    if actual is None:
        return "U"

    try:
        if op == "eq":
            return "T" if actual == expected else "F"
        if op == "ne":
            return "T" if actual != expected else "F"
        if op == "gt":
            return "T" if actual > expected else "F"
        if op == "gte":
            return "T" if actual >= expected else "F"
        if op == "lt":
            return "T" if actual < expected else "F"
        if op == "lte":
            return "T" if actual <= expected else "F"
        if op == "in":
            return "T" if actual in expected else "F"
        if op == "not_in":
            return "T" if actual not in expected else "F"
    except TypeError:
        # Incompatible types (e.g., string compared with integer) -> Unknown
        return "U"

    return "U"


def _eval_node(
    node: RuleNode,
    profile: Dict[str, Any],
    traces: List[Dict[str, Any]],
    missing_fields: Set[str],
    exclusions: List[str],
    *,
    track_exclusions: bool = True,
) -> TriBool:
    if isinstance(node, AtomicRule):
        actual = profile.get(node.field)
        result = _compare(actual, node.op, node.value)

        if actual is None:
            missing_fields.add(node.field)

        traces.append(
            {
                "rule_id": node.id,
                "field": node.field,
                "op": node.op,
                "expected": node.value,
                "actual": actual,
                "result": result,
                "evidence_ref": node.evidence_ref,
            }
        )
        if result == "F" and track_exclusions:
            exclusions.append(node.id)
        return result

    if node.all is not None:
        results = [
            _eval_node(
                child, profile, traces, missing_fields, exclusions,
                track_exclusions=track_exclusions,
            )
            for child in node.all
        ]
        if any(r == "F" for r in results):
            return "F"
        if all(r == "T" for r in results):
            return "T"
        return "U"

    if node.any is not None:
        results = [
            _eval_node(
                child, profile, traces, missing_fields, exclusions,
                track_exclusions=False,
            )
            for child in node.any
        ]
        if any(r == "T" for r in results):
            return "T"
        if all(r == "F" for r in results):
            return "F"
        return "U"

    if node.not_ is not None:
        child_res = _eval_node(
            node.not_, profile, traces, missing_fields, exclusions,
            track_exclusions=False,
        )
        if child_res == "T":
            return "F"
        if child_res == "F":
            return "T"
        return "U"

    return "U"



def evaluate(
    scheme_id: str,
    profile: Dict[str, Any],
    registry: Dict[str, SchemeRecord],
    *,
    allow_test_only: bool = False,
) -> Dict[str, Any]:
    """Shared service contract: deterministic evaluation returning verdict, traces, and missing fields."""
    scheme = registry.get(scheme_id)
    if scheme is None:
        return {
            "ok": False,
            "error_code": "SCHEME_NOT_FOUND",
            "message": f"Scheme '{scheme_id}' is not in the curated registry.",
        }

    # Unverified rules override verdict to undetermined
    if scheme.verification_status == "unverified" or (
        scheme.verification_status == "verified_for_test_only" and not allow_test_only
    ):
        return {
            "ok": True,
            "scheme_id": scheme.id,
            "rule_version": scheme.version,
            "verdict": "undetermined",
            "reason": f"Scheme verification_status is '{scheme.verification_status}'.",
            "traces": [],
            "missing_fields": [],
            "exclusions": [],
            "application_status": scheme.application_status,
        }

    traces: List[Dict[str, Any]] = []
    missing_fields: Set[str] = set()
    exclusions: List[str] = []

    raw_result = _eval_node(
        scheme.eligibility, profile, traces, missing_fields, exclusions
    )

    return {
        "ok": True,
        "scheme_id": scheme.id,
        "rule_version": scheme.version,
        "verdict": _VERDICT_MAP[raw_result],
        "traces": traces,
        "missing_fields": sorted(missing_fields),
        "exclusions": exclusions,
        "application_status": scheme.application_status,
    }
