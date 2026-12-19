from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from app.knowledge.loader import SchemeRecord


def build_plan(
    assessments: List[Dict[str, Any]],
    registry: Dict[str, SchemeRecord],
) -> Dict[str, Any]:
    """
    Shared service contract: current assessments -> structured documents,
    official links, offline steps, and deterministic plan revision.
    """
    actionable: List[Dict[str, Any]] = []
    follow_up_needed: List[Dict[str, Any]] = []

    for assessment in assessments:
        if not assessment.get("ok"):
            continue
        scheme_id = assessment.get("scheme_id")
        verdict = assessment.get("verdict")
        scheme = registry.get(scheme_id)
        if scheme is None:
            continue

        if verdict == "potentially_eligible":
            actionable.append(
                {
                    "scheme_id": scheme.id,
                    "rule_version": scheme.version,
                    "localized_names": scheme.localized_names,
                    "application_status": scheme.application_status,
                    "deadline": scheme.deadline,
                    "application_link": str(scheme.application_link)
                    if scheme.application_link
                    else None,
                    "documents": scheme.documents.model_dump(),
                    "offline_steps": [s.model_dump() for s in scheme.offline_steps],
                    "sources": [s.model_dump(mode="json") for s in scheme.sources],
                }
            )
        elif verdict == "more_information_needed":
            follow_up_needed.append(
                {
                    "scheme_id": scheme.id,
                    "missing_fields": assessment.get("missing_fields", []),
                }
            )

    payload = {
        "actionable_schemes": actionable,
        "follow_up_needed": follow_up_needed,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    plan_revision = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    return {
        "ok": True,
        "plan_revision": plan_revision,
        "disclaimer": "Preliminary guidance only; not an official government approval.",
        **payload,
    }
