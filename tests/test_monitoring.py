from __future__ import annotations

from app.contracts import ALLOWED_FIELDS
from app.monitoring import ChangeType, SchemeMonitorService, UpdateStatus
from app.profiles import NotificationPreferences, ProfileCreateRequest, ProfileService, ProfileStore


def _make_profile(service: ProfileService, *, sms_enabled: bool, state: str | None = None, lang: str = "en"):
    attrs = {}
    if state is not None and "state" in ALLOWED_FIELDS:
        attrs["state"] = state
    return service.create_profile(
        ProfileCreateRequest(
            consent_given=True,
            attributes=attrs,
            preferences=NotificationPreferences(
                sms_enabled=sms_enabled,
                scheme_updates=sms_enabled,
                preferred_language=lang,
            ),
        )
    )


def test_detects_no_change_and_verified_update_with_history() -> None:
    monitor = SchemeMonitorService()
    baseline = {
        "name": "PM-KISAN",
        "state": "central",
        "benefit": "INR 6000/year",
        "official_source_url": "https://pmkisan.gov.in/",
    }
    snap1 = monitor.register_baseline("pm_kisan", baseline)
    assert snap1.version == 1

    same, staged = monitor.evaluate_candidate("pm_kisan", dict(baseline), verified=True)
    assert same.version == 1
    assert staged is None

    updated = dict(baseline, benefit="INR 8000/year")
    snap2, staged = monitor.evaluate_candidate("pm_kisan", updated, verified=True)
    assert staged is None
    assert snap2.version == 2
    assert len(monitor.get_version_history("pm_kisan")) == 2


def test_unverified_update_is_staged_and_not_published() -> None:
    monitor = SchemeMonitorService()
    baseline = {
        "name": "Lakshmirs Bhandar",
        "state": "West Bengal",
        "benefit": "INR 1000/month",
        "official_source_url": "https://socialsecurity.wb.gov.in/",
    }
    monitor.register_baseline("lakshmir_bhandar", baseline)

    unverified = dict(baseline, benefit="INR 2000/month")
    current, staged = monitor.evaluate_candidate(
        "lakshmir_bhandar",
        unverified,
        verified=False,
        reason="Third-party blog claim",
    )
    assert current.version == 1
    assert staged is not None
    assert staged.status == UpdateStatus.PENDING_REVIEW
    assert staged.change_type == ChangeType.UPDATED_SCHEME
    assert staged.changed_fields == ["benefit"]

    approved = monitor.approve_staged_update(staged.update_id)
    assert approved.version == 2
    assert monitor.list_pending_reviews() == []


def test_matching_and_consent_gated_alerts_treat_unknown_as_eligible_to_notify() -> None:
    store = ProfileStore(db_path=":memory:")
    profile_service = ProfileService(store=store)
    monitor = SchemeMonitorService(profile_store=store)

    _make_profile(profile_service, sms_enabled=True, state="West Bengal", lang="bn")
    _make_profile(profile_service, sms_enabled=True, state=None, lang="hi")  # Unknown -> must not be treated as F
    _make_profile(profile_service, sms_enabled=False, state="West Bengal", lang="en")  # Opted out
    _make_profile(profile_service, sms_enabled=True, state="Maharashtra", lang="en")  # Fails state check -> F

    monitor.register_baseline(
        "lakshmir_bhandar",
        {
            "name": "Lakshmir Bhandar",
            "state": "West Bengal",
            "official_source_url": "https://socialsecurity.wb.gov.in/",
        },
    )

    drafts = monitor.match_and_draft_alerts("lakshmir_bhandar")
    statuses = sorted(d.eligibility_status for d in drafts)
    if "state" in ALLOWED_FIELDS:
        assert statuses == ["T", "U"]
        assert all("https://socialsecurity.wb.gov.in/" in d.message for d in drafts)
    else:
        assert all(d.eligibility_status == "U" for d in drafts)


def test_register_baseline_rejects_unverified_or_empty_url():
    import pytest
    from app.monitoring.service import SchemeMonitorService

    monitor = SchemeMonitorService()
    with pytest.raises(ValueError):
        monitor.register_baseline(
            "s1",
            {
                "verification_status": "unverified",
                "official_source_url": "https://example.gov.in",
                "benefits_summary": "test",
            },
        )
    with pytest.raises(ValueError):
        monitor.register_baseline(
            "s2",
            {
                "verification_status": "verified",
                "official_source_url": "   ",
                "benefits_summary": "test",
            },
        )


def test_approve_staged_update_rejects_empty_url_without_popping():
    import pytest
    from app.monitoring.service import SchemeMonitorService

    monitor = SchemeMonitorService()
    _, staged = monitor.evaluate_candidate(
        "s_new",
        {
            "verification_status": "verified",
            "official_source_url": "   ",
            "benefits_summary": "New scheme",
        },
        verified=True,
    )
    assert staged is not None
    with pytest.raises(ValueError):
        monitor.approve_staged_update(staged.update_id)
    assert staged.update_id in monitor._staged


def test_scheme_updates_false_suppresses_alerts():
    from app.monitoring.service import SchemeMonitorService
    from app.profiles.service import ProfileService
    from app.profiles.store import ProfileStore

    store = ProfileStore(db_path=":memory:")
    svc = ProfileService(store=store)
    _make_profile(svc, sms_enabled=True, state="WB", lang="en")
    p = store.list_consented(sms_only=True)[0]
    p.preferences.scheme_updates = False
    store.save(p)

    monitor = SchemeMonitorService(profile_store=store)
    monitor.register_baseline(
        "s_wb",
        {
            "verification_status": "verified",
            "official_source_url": "https://example.gov.in",
            "benefits_summary": "WB grant",
            "eligibility": {
                "all": [{"id": "r1", "field": "age", "op": "gte", "value": 18, "evidence_ref": "e1"}]
            },
        },
    )
    alerts = monitor.match_and_draft_alerts("s_wb")
    assert alerts == []


def test_default_matcher_handles_nested_any_not_and_in():
    from app.monitoring.service import _default_matcher

    payload = {
        "eligibility": {
            "all": [
                {"id": "r1", "field": "state", "op": "in", "value": ["WB", "BR"], "evidence_ref": "e1"},
                {"not": {"id": "r2", "field": "student", "op": "eq", "value": False, "evidence_ref": "e2"}},
            ]
        }
    }
    assert _default_matcher({"state": "WB", "student": True}, payload) == "T"
    assert _default_matcher({"state": "MH", "student": True}, payload) == "F"
    assert _default_matcher({"state": "WB", "student": False}, payload) == "F"
    assert _default_matcher({"state": "WB"}, payload) == "U"


def test_null_source_and_contradictory_verification_blocked():
    import pytest
    from app.monitoring.service import SchemeMonitorService

    monitor = SchemeMonitorService()

    # Null or non-http(s) official_source_url must be rejected
    with pytest.raises(ValueError):
        monitor.register_baseline(
            "s_null",
            {
                "verification_status": "verified",
                "official_source_url": None,
                "benefits_summary": "test",
            },
        )
    with pytest.raises(ValueError):
        monitor.register_baseline(
            "s_bad_url",
            {
                "verification_status": "verified",
                "official_source_url": "not-a-url",
                "benefits_summary": "test",
            },
        )

    # evaluate_candidate(..., verified=True) must stage contradictory unverified payloads
    snap, staged = monitor.evaluate_candidate(
        "s_contra",
        {
            "verification_status": "unverified",
            "official_source_url": "https://example.gov.in/scheme",
            "benefits_summary": "Contradictory",
        },
        verified=True,
    )
    assert snap is None
    assert staged is not None


def test_localized_alerts_contain_real_unicode_scripts():
    from app.monitoring.service import _format_alert

    hi_msg = _format_alert("Lakshmir Bhandar", "https://example.gov.in", "hi", "T")
    bn_msg = _format_alert("Lakshmir Bhandar", "https://example.gov.in", "bn", "T")
    assert any("\u0900" <= ch <= "\u097f" for ch in hi_msg), f"Expected Devanagari in {hi_msg!r}"
    assert any("\u0980" <= ch <= "\u09ff" for ch in bn_msg), f"Expected Bengali in {bn_msg!r}"


def test_approve_staged_unverified_payload_promotes_cleanly():
    from app.monitoring.service import SchemeMonitorService

    monitor = SchemeMonitorService()
    snap, staged = monitor.evaluate_candidate(
        "s_manual",
        {
            "name": "Manual Scheme",
            "verification_status": "unverified",
            "official_source_url": "https://example.gov.in/manual",
            "benefits_summary": "Pending manual review",
        },
        verified=False,
    )
    assert snap is None
    assert staged is not None

    approved = monitor.approve_staged_update(staged.update_id)
    assert approved.scheme_id == "s_manual"
    assert approved.version == 1


def test_default_matcher_central_scheme_fallback():
    from app.monitoring.service import _default_matcher

    class _DummyProfile:
        attributes = {"state": "West Bengal"}

    payload = {"state": "central", "name": "PM Scheme"}
    assert _default_matcher(_DummyProfile(), payload) == "T"


def test_malformed_source_urls_rejected():
    import pytest
    from app.monitoring.service import SchemeMonitorService

    monitor = SchemeMonitorService()
    for bad_url in ("https:///path", "https://not a host", "ftp://example.gov.in/scheme", "   "):
        with pytest.raises(ValueError):
            monitor.register_baseline(
                "s_bad",
                {
                    "name": "Bad URL Scheme",
                    "verification_status": "verified",
                    "official_source_url": bad_url,
                },
            )
