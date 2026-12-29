from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.monitoring.models import (
    ChangeType,
    NotificationDraft,
    SchemeSnapshot,
    StagedSchemeUpdate,
    UpdateStatus,
    utc_now,
)
from app.profiles.models import UserProfile
from app.profiles.store import ProfileStore


def compute_content_hash(payload: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of a scheme record."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def diff_payloads(old_payload: Dict[str, Any], new_payload: Dict[str, Any]) -> List[str]:
    """Return sorted top-level keys that were added, removed, or changed."""
    all_keys = set(old_payload.keys()) | set(new_payload.keys())
    return sorted(k for k in all_keys if old_payload.get(k) != new_payload.get(k))


def _default_matcher(profile: Any, payload: Dict[str, Any]) -> str:
    """Delegate scheme matching to M3's deterministic tri-state evaluator."""
    from app.eligibility.evaluator import _eval_node
    from app.knowledge.loader import AtomicRule, RuleGroup

    attrs = getattr(profile, "attributes", None)
    if attrs is None:
        attrs = profile if isinstance(profile, dict) else {}

    eligibility = payload.get("eligibility")
    if not eligibility:
        target_state = payload.get("state")
        if target_state is None:
            return "U"
        user_state = attrs.get("state")
        if user_state is None:
            return "U"
        return "T" if str(user_state).strip().lower() == str(target_state).strip().lower() else "F"

    # Build a validated RuleNode using the real loader models when possible
    def _ensure_evidence(node: Any) -> Any:
        if isinstance(node, dict):
            if "field" in node and "op" in node:
                d = dict(node)
                d.setdefault("evidence_ref", "monitoring")
                d.setdefault("id", d["field"])
                return d
            return {k: _ensure_evidence(v) for k, v in node.items()}
        if isinstance(node, list):
            return [_ensure_evidence(x) for x in node]
        return node

    try:
        sanitized = _ensure_evidence(eligibility)
        if "field" in sanitized and "op" in sanitized:
            node = AtomicRule.model_validate(sanitized)
        else:
            node = RuleGroup.model_validate(sanitized)
        return _eval_node(node, attrs, [], set(), [])
    except Exception:
        return "U"


def _format_alert(scheme_name: str, source_url: str, lang: str, eligibility_status: str) -> str:
    prefix = (
        f"You may be eligible for {scheme_name}"
        if eligibility_status == "T"
        else f"New update for {scheme_name} (eligibility needs more details)"
    )
    if lang == "hi":
        prefix = (
            f"à¤†à¤ª {scheme_name} à¤•à¥‡ à¤²à¤¿à¤ à¤ªà¤¾à¤¤à¥à¤° à¤¹à¥‹ à¤¸à¤•à¤¤à¥‡ à¤¹à¥ˆà¤‚"
            if eligibility_status == "T"
            else f"{scheme_name} à¤•à¥‡ à¤²à¤¿à¤ à¤¨à¤¯à¤¾ à¤…à¤ªà¤¡à¥‡à¤Ÿ (à¤ªà¤¾à¤¤à¥à¤°à¤¤à¤¾ à¤•à¥€ à¤ªà¥à¤·à¥à¤Ÿà¤¿ à¤†à¤µà¤¶à¥à¤¯à¤• à¤¹à¥ˆ)"
        )
    elif lang == "bn":
        prefix = (
            f"à¦†à¦ªà¦¨à¦¿ {scheme_name}-à¦à¦° à¦œà¦¨à§à¦¯ à¦¯à§‹à¦—à§à¦¯ à¦¹à¦¤à§‡ à¦ªà¦¾à¦°à§‡à¦¨"
            if eligibility_status == "T"
            else f"{scheme_name}-à¦à¦° à¦¨à¦¤à§à¦¨ à¦†à¦ªà¦¡à§‡à¦Ÿ (à¦¯à§‹à¦—à§à¦¯à¦¤à¦¾ à¦¯à¦¾à¦šà¦¾à¦‡ à¦ªà§à¦°à¦¯à¦¼à§‹à¦œà¦¨)"
        )
    return f"{prefix}. Official source: {source_url}"



class SchemeMonitorService:
    """Monitors verified scheme updates, preserves version history, and emits consent-gated alerts."""

    def __init__(
        self,
        profile_store: Optional[ProfileStore] = None,
        matcher: Optional[Callable[[UserProfile, Dict[str, Any]], str]] = None,
    ) -> None:
        self.profile_store = profile_store
        self.matcher = matcher or _default_matcher
        self._registry: Dict[str, SchemeSnapshot] = {}
        self._history: Dict[str, List[SchemeSnapshot]] = {}
        self._staged: Dict[str, StagedSchemeUpdate] = {}

    def register_baseline(self, scheme_id: str, payload: Dict[str, Any]) -> SchemeSnapshot:
        """Seed the versioned registry with an already-verified scheme record."""
        source_url = str(payload.get("official_source_url", "")).strip()
        if not source_url:
            raise ValueError("Baseline scheme must include a non-empty official_source_url.")
        status = payload.get("verification_status")
        if status is not None and status != "verified":
            raise ValueError(f"Cannot register scheme with verification_status={status!r} as a verified baseline.")
        snap = SchemeSnapshot(
            scheme_id=scheme_id,
            name=str(payload.get("name", scheme_id)),
            official_source_url=source_url,
            version=1,
            content_hash=compute_content_hash(payload),
            payload=dict(payload),
        )
        self._registry[scheme_id] = snap
        self._history.setdefault(scheme_id, []).append(snap)
        return snap

    def evaluate_candidate(
        self,
        scheme_id: str,
        candidate_payload: Dict[str, Any],
        *,
        verified: bool,
        reason: str = "Automated check",
    ) -> Tuple[Optional[SchemeSnapshot], Optional[StagedSchemeUpdate]]:
        """
        Compare a candidate scheme payload against the current registry.
        - Unverified updates are ALWAYS staged for manual review and never published.
        - Verified new/changed records update the registry and preserve the previous version.
        """
        candidate_hash = compute_content_hash(candidate_payload)
        source_url = str(candidate_payload.get("official_source_url") or "").strip()
        current = self._registry.get(scheme_id)

        if current is not None and current.content_hash == candidate_hash:
            return current, None

        change_type = ChangeType.NEW_SCHEME if current is None else ChangeType.UPDATED_SCHEME
        changed_fields = (
            sorted(candidate_payload.keys())
            if current is None
            else diff_payloads(current.payload, candidate_payload)
        )

        if not verified or not source_url:
            staged = StagedSchemeUpdate(
                update_id=f"upd_{uuid.uuid4().hex[:10]}",
                scheme_id=scheme_id,
                change_type=change_type,
                status=UpdateStatus.PENDING_REVIEW,
                changed_fields=changed_fields,
                previous_version=current.version if current else None,
                proposed_hash=candidate_hash,
                official_source_url=source_url,
                reason=reason if verified else f"Unverified source: {reason}",
                proposed_payload=dict(candidate_payload),
            )
            self._staged[staged.update_id] = staged
            return current, staged

        next_version = 1 if current is None else current.version + 1
        snapshot = SchemeSnapshot(
            scheme_id=scheme_id,
            name=str(candidate_payload.get("name", scheme_id)),
            official_source_url=source_url,
            version=next_version,
            content_hash=candidate_hash,
            last_verified_at=utc_now(),
            payload=dict(candidate_payload),
        )
        self._registry[scheme_id] = snapshot
        self._history.setdefault(scheme_id, []).append(snapshot)
        return snapshot, None

    def get_version_history(self, scheme_id: str) -> List[SchemeSnapshot]:
        return list(self._history.get(scheme_id, []))

    def list_pending_reviews(self) -> List[StagedSchemeUpdate]:
        return list(self._staged.values())

    def approve_staged_update(self, update_id: str, official_source_url: Optional[str] = None) -> SchemeSnapshot:
        staged = self._staged[update_id]
        source_url = (official_source_url or staged.official_source_url or "").strip()
        if not source_url:
            raise ValueError(f"Cannot approve staged update '{update_id}' without a non-empty official_source_url.")
        staged = self._staged.pop(update_id)
        payload = dict(staged.proposed_payload)
        payload["official_source_url"] = source_url
        snapshot, _ = self.evaluate_candidate(
            staged.scheme_id,
            payload,
            verified=True,
            reason=f"Manually approved ({update_id})",
        )
        assert snapshot is not None
        return snapshot

    def match_and_draft_alerts(self, scheme_id: str) -> List[NotificationDraft]:
        """Match a verified scheme against SMS-consented user profiles and draft alerts."""
        if self.profile_store is None or scheme_id not in self._registry:
            return []

        snapshot = self._registry[scheme_id]
        consented_profiles = self.profile_store.list_consented(sms_only=True)
        drafts: List[NotificationDraft] = []

        for profile in consented_profiles:
            if not profile.preferences.scheme_updates:
                continue
            result = self.matcher(profile, snapshot.payload)
            if result not in ("T", "U"):
                continue
            lang = profile.preferences.preferred_language
            drafts.append(
                NotificationDraft(
                    user_id=profile.user_id,
                    scheme_id=snapshot.scheme_id,
                    scheme_name=snapshot.name,
                    language=lang,
                    official_source_url=snapshot.official_source_url,
                    message=_format_alert(snapshot.name, snapshot.official_source_url, lang, result),
                    eligibility_status=result,
                )
            )
        return drafts
