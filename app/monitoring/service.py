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


def _default_matcher(profile: UserProfile, scheme_payload: Dict[str, Any]) -> str:
    """
    Deterministic tri-state matcher returning 'T', 'F', or 'U'.
    Evaluates eligibility.all rules when present; preserves unknown ('U') as unknown.
    """
    eligibility = scheme_payload.get("eligibility")
    if isinstance(eligibility, dict) and isinstance(eligibility.get("all"), list):
        has_unknown = False
        for rule in eligibility["all"]:
            field = rule.get("field")
            op = rule.get("op")
            expected = rule.get("value")
            if field not in profile.attributes or profile.attributes.get(field) is None:
                has_unknown = True
                continue
            actual = profile.attributes.get(field)
            if op == "eq":
                ok = str(actual).strip().lower() == str(expected).strip().lower()
            elif op == "gte":
                try:
                    ok = actual >= expected
                except TypeError:
                    has_unknown = True
                    continue
            elif op == "lte":
                try:
                    ok = actual <= expected
                except TypeError:
                    has_unknown = True
                    continue
            else:
                has_unknown = True
                continue
            if not ok:
                return "F"
        return "U" if has_unknown else "T"

    required_state = scheme_payload.get("state")
    user_state = profile.attributes.get("state")
    if required_state and str(required_state).lower() not in ("all", "central", "india"):
        if user_state is None:
            return "U"
        if str(user_state).strip().lower() != str(required_state).strip().lower():
            return "F"
    return "T" if user_state is not None else "U"


def _format_alert(scheme_name: str, url: str, language: str, status: str) -> str:
    if status == "U":
        if language == "hi":
            return f"Haq Mera AI अपडेट: '{scheme_name}' में बदलाव हुआ है। पात्रता की पुष्टि के लिए कॉल करें: {url}"
        if language == "bn":
            return f"Haq Mera AI আপডেট: '{scheme_name}' প্রকল্পে পরিবর্তন হয়েছে। যোগ্যতা যাচাই করতে কল করুন: {url}"
        return f"Haq Mera AI alert: '{scheme_name}' has an update. More info is needed to confirm eligibility: {url}"

    if language == "hi":
        return f"Haq Mera AI अपडेट: '{scheme_name}' आपके लिए प्रासंगिक हो सकती है। आधिकारिक लिंक: {url}"
    if language == "bn":
        return f"Haq Mera AI আপডেট: '{scheme_name}' আপনার জন্য প্রযোজ্য হতে পারে। অফিসিয়াল লিঙ্ক: {url}"
    return f"Haq Mera AI alert: '{scheme_name}' may match your profile. Official source: {url}"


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
        source_url = str(candidate_payload.get("official_source_url", ""))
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
