from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.knowledge.loader import SchemeRecord


def search_schemes(
    query: str,
    registry: Dict[str, SchemeRecord],
    filters: Optional[Dict[str, Any]] = None,
    *,
    limit: int = 5,
) -> Dict[str, Any]:
    """
    Shared service contract: query + confirmed filters -> ranked candidate IDs
    and brief evidence-backed summaries.
    """
    filters = filters or {}
    q = (query or "").strip().lower()
    tokens = [t for t in q.split() if len(t) > 1]

    confirmed_jurisdiction = filters.get("jurisdiction")
    if isinstance(confirmed_jurisdiction, str):
        confirmed_jurisdiction = confirmed_jurisdiction.strip().lower()

    category_filter = filters.get("category")
    if isinstance(category_filter, str):
        category_filter = category_filter.strip().lower()

    scored: List[tuple[int, SchemeRecord]] = []

    for record in registry.values():
        # Filter only on explicitly confirmed jurisdiction/category
        if confirmed_jurisdiction and record.jurisdiction.lower() not in {
            confirmed_jurisdiction,
            "central",
        }:
            continue
        if category_filter and record.category.lower() != category_filter:
            continue

        # Build searchable text across localized names, aliases, category, and summary
        haystack_parts = [
            record.id,
            record.category,
            record.jurisdiction,
            record.benefits_summary,
            *(record.localized_benefits_summary or {}).values(),
            *record.localized_names.values(),
            *record.aliases,
        ]
        haystack = " ".join(haystack_parts).lower()

        if not q:
            score = 1
        else:
            score = 0
            if q in haystack:
                score += 5
            for tok in tokens:
                if tok in haystack:
                    score += 2
            # Boost exact alias or localized name matches
            if any(q == alias.lower() for alias in record.aliases):
                score += 4
            if any(q == name.lower() for name in record.localized_names.values()):
                score += 4

        if score > 0:
            scored.append((score, record))

    scored.sort(key=lambda item: (-item[0], item[1].id))
    candidates = [
        {
            "scheme_id": rec.id,
            "version": rec.version,
            "localized_names": rec.localized_names,
            "jurisdiction": rec.jurisdiction,
            "category": rec.category,
            "benefits_summary": rec.benefits_summary,
            "localized_benefits_summary": rec.localized_benefits_summary,
            "application_status": rec.application_status,
            "score": score,
        }
        for score, rec in scored[:limit]
    ]

    if not candidates:
        return {
            "ok": True,
            "candidates": [],
            "needs_clarification": True,
            "message": "No matching schemes found in the curated registry. Try asking about a different category or state.",
        }

    return {
        "ok": True,
        "candidates": candidates,
        "needs_clarification": False,
    }
