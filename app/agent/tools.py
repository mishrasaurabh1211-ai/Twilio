from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.contracts import (
    ActionPlanResult,
    AssessmentResult,
    CallerProfile,
    SearchSchemesResult,
)
from app.eligibility.evaluator import evaluate as m3_evaluate
from app.eligibility.planner import build_plan as m3_build_plan
from app.knowledge.loader import SchemeRecord, get_scheme as m3_get_scheme
from app.knowledge.search import search_schemes as m3_search_schemes


class AgentToolkit:
    """Validated tool interface over M3's deterministic services (no SMS tool access)."""

    def __init__(
        self,
        registry: Dict[str, SchemeRecord],
        *,
        allow_test_only: bool = False,
    ) -> None:
        self._registry = registry
        self._allow_test_only = allow_test_only

    def search_schemes(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        *,
        limit: int = 5,
    ) -> SearchSchemesResult:
        raw = m3_search_schemes(query, self._registry, filters=filters, limit=limit)
        return SearchSchemesResult.model_validate(raw)

    def get_scheme(self, scheme_id: str) -> Dict[str, Any]:
        if not scheme_id or not scheme_id.strip():
            return {
                "ok": False,
                "error_code": "INVALID_SCHEME_ID",
                "message": "Scheme ID must be a non-empty string.",
            }
        return m3_get_scheme(scheme_id.strip(), self._registry)

    def evaluate(
        self,
        scheme_id: str,
        profile: CallerProfile,
    ) -> AssessmentResult:
        raw = m3_evaluate(
            scheme_id,
            profile.confirmed_values(),
            self._registry,
            allow_test_only=self._allow_test_only,
        )
        raw["profile_revision"] = profile.revision
        return AssessmentResult.model_validate(raw)

    def build_plan(
        self,
        assessments: List[AssessmentResult],
    ) -> ActionPlanResult:
        raw_assessments = [a.model_dump(exclude_none=True) for a in assessments]
        raw = m3_build_plan(raw_assessments, self._registry)
        return ActionPlanResult.model_validate(raw)

    def scheme_display_name(
        self,
        scheme_id: str,
        lang_code: str = "en",
    ) -> str:
        record = self._registry.get(scheme_id)
        if record is None:
            return scheme_id
        return record.localized_names.get(
            lang_code,
            record.localized_names.get("en", scheme_id),
        )

    def scheme_benefits_summary(
        self,
        scheme_id: str,
        lang_code: str = "en",
    ) -> Optional[str]:
        record = self._registry.get(scheme_id)
        if record is None:
            return None
        if record.localized_benefits_summary:
            localized = record.localized_benefits_summary.get(lang_code)
            if localized:
                return localized
            fallback_en = record.localized_benefits_summary.get("en")
            if fallback_en:
                return fallback_en
        return record.benefits_summary or None