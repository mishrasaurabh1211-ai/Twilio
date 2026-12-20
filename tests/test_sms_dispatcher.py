from unittest.mock import Mock

import pytest

from app.contracts import (
    ActionPlanResult,
    ConsentState,
    Language,
    SendPlanResult,
    SendState,
    SessionState,
)

from app.messaging.dispatcher import (
    validate_dispatch,
    claim_dispatch,
    transition_send_state,
    send_plan,
)

from app.messaging.formatter import format_sms
from app.messaging.segments import analyze_sms
from app.messaging.receipts import SMSReceipt, SMSReceiptStore
from app.messaging.service import TwilioSMSService


RECIPIENT = "+919876543210"
MAX_SEGMENTS = 10
MESSAGE_SID = "SM" + "a" * 32


@pytest.fixture
def plan():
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
                    "bn": "উদাহরণ বৃত্তি",
                },
                "application_status": "open",
                "deadline": "2027-01-31",
                "application_link": "https://example.gov.in/",
                "documents": {
                    "mandatory": ["Aadhaar Card"],
                    "optional": [],
                },
                "offline_steps": [],
                "sources": [],
            }
        ],
        "follow_up_needed": [],
    })


@pytest.fixture
def session(plan):
    return SessionState(
        call_id="test_call",
        language=Language.EN,
        recipient_verified=True,
        consent_state=ConsentState.GRANTED,
        action_plan=plan,
        consented_plan_revision=plan.plan_revision,
    )


@pytest.fixture
def service():
    mock_service = Mock(spec=TwilioSMSService)

    mock_service.send_sms.return_value = {
        "ok": True,
        "uncertain": False,
        "status": "queued",
        "message_sid": MESSAGE_SID,
        "error_code": None,
    }

    return mock_service


def dispatch(
    session,
    plan,
    service,
    recipient=RECIPIENT,
    max_segments=MAX_SEGMENTS,
    receipt_store=None,
    allow_compact=False,
):
    if receipt_store is None:
        receipt_store = SMSReceiptStore()

    return send_plan(
        session,
        plan,
        recipient=recipient,
        service=service,
        max_segments=max_segments,
        receipt_store=receipt_store,
        allow_compact=allow_compact,
    )


# ---------------------------------------
# Dispatch validation tests
# ---------------------------------------


def test_valid_dispatch(session, plan):
    assert validate_dispatch(session, plan) is None


def test_unverified_recipient(session, plan, service):
    session.recipient_verified = False

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "RECIPIENT_NOT_VERIFIED"
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


@pytest.mark.parametrize(
    "consent",
    [
        ConsentState.NOT_ASKED,
        ConsentState.PENDING,
        ConsentState.DECLINED,
        ConsentState.INVALIDATED,
    ],
)
def test_consent_not_granted(
    session, plan, service, consent
):
    session.consent_state = consent

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "CONSENT_NOT_GRANTED"
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


def test_missing_action_plan(session, plan, service):
    session.action_plan = None

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "NO_ACTION_PLAN"

    service.send_sms.assert_not_called()


def test_consent_revision_mismatch(
    session, plan, service
):
    session.consented_plan_revision = "old_revision"

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "CONSENT_REVISION_MISMATCH"

    service.send_sms.assert_not_called()


def test_plan_mismatch(session, plan, service):
    modified_plan = plan.model_copy(deep=True)

    modified_plan.actionable_schemes[0].deadline = (
        "2027-02-28"
    )

    result = dispatch(
        session, modified_plan, service
    )

    assert result.ok is False
    assert result.error_code == "PLAN_MISMATCH"

    service.send_sms.assert_not_called()


def test_unsuccessful_plan(session, plan, service):
    plan.ok = False
    session.action_plan = plan

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "INVALID_ACTION_PLAN"

    service.send_sms.assert_not_called()


def test_empty_actionable_plan(session, plan, service):
    plan.actionable_schemes = []
    session.action_plan = plan

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "NO_ACTIONABLE_SCHEMES"

    service.send_sms.assert_not_called()


def test_profile_change_invalidates_dispatch(
    session, plan, service
):
    session.invalidate_on_profile_change()

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert session.consent_state == ConsentState.INVALIDATED
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


# ---------------------------------------
# Dispatch claiming and state tests
# ---------------------------------------


def test_claim_dispatch(session, plan):
    assert claim_dispatch(session, plan) is None
    assert session.send_state == SendState.CLAIMED


def test_duplicate_claim(session, plan):
    assert claim_dispatch(session, plan) is None

    assert (
        claim_dispatch(session, plan)
        == "ALREADY_CLAIMED_OR_SENT"
    )


def test_valid_state_transitions(session):
    assert transition_send_state(
        session, SendState.CLAIMED
    )

    assert transition_send_state(
        session, SendState.SENT
    )

    assert transition_send_state(
        session, SendState.DELIVERED
    )

    assert session.send_state == SendState.DELIVERED


def test_invalid_state_transition(session):
    assert not transition_send_state(
        session, SendState.DELIVERED
    )

    assert session.send_state == SendState.NOT_SENT


@pytest.mark.parametrize(
    "state",
    [SendState.DELIVERED, SendState.FAILED],
)
def test_terminal_state_cannot_reset(session, state):
    session.send_state = state

    assert not transition_send_state(
        session, SendState.NOT_SENT
    )

    assert session.send_state == state


# ---------------------------------------
# Pre-submission checks
# ---------------------------------------


def test_invalid_recipient(session, plan, service):
    result = dispatch(
        session,
        plan,
        service,
        recipient="invalid_number",
    )

    assert result.ok is False
    assert result.error_code == "INVALID_RECIPIENT"
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


@pytest.mark.parametrize("limit", [0, -1, 1.5, True])
def test_invalid_segment_limit(
    session, plan, service, limit
):
    result = dispatch(
        session,
        plan,
        service,
        max_segments=limit,
    )

    assert result.ok is False
    assert result.error_code == "INVALID_SEGMENT_LIMIT"
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


def test_segment_limit_exceeded(session, plan, service):
    result = dispatch(
        session,
        plan,
        service,
        max_segments=1,
    )

    assert result.ok is False
    assert result.error_code == "SEGMENT_LIMIT_EXCEEDED"
    assert session.send_state == SendState.NOT_SENT

    service.send_sms.assert_not_called()


# ---------------------------------------
# Complete dispatch workflow tests
# ---------------------------------------


@pytest.mark.parametrize(
    "language",
    [Language.EN, Language.HI, Language.BN],
)
def test_successful_dispatch(
    session, plan, service, language
):
    session.language = language

    result = dispatch(session, plan, service)

    assert isinstance(result, SendPlanResult)
    assert result.ok is True
    assert result.send_state == SendState.SENT
    assert result.plan_revision == plan.plan_revision
    assert result.error_code is None

    service.send_sms.assert_called_once_with(
        recipient=RECIPIENT,
        body=format_sms(plan, language),
        max_segments=MAX_SEGMENTS,
    )


def test_claim_before_submission(session, plan, service):
    def mock_send(**kwargs):
        assert session.send_state == SendState.CLAIMED

        return {
            "ok": True,
            "uncertain": False,
            "status": "queued",
            "message_sid": MESSAGE_SID,
        }

    service.send_sms.side_effect = mock_send

    result = dispatch(session, plan, service)

    assert result.ok is True
    assert session.send_state == SendState.SENT


def test_confirmed_delivery(session, plan, service):
    service.send_sms.return_value = {
        "ok": True,
        "uncertain": False,
        "status": "delivered",
        "message_sid": MESSAGE_SID,
    }

    result = dispatch(session, plan, service)

    assert result.ok is True
    assert result.send_state == SendState.DELIVERED


def test_confirmed_failure(session, plan, service):
    service.send_sms.return_value = {
        "ok": False,
        "uncertain": False,
        "error_code": "572006",
    }

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.send_state == SendState.FAILED
    assert result.error_code == "572006"


def test_uncertain_submission(session, plan, service):
    service.send_sms.return_value = {
        "ok": False,
        "uncertain": True,
        "error_code": "SUBMISSION_UNCERTAIN",
    }

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.send_state == SendState.CLAIMED
    assert result.error_code == "SUBMISSION_UNCERTAIN"

    service.send_sms.assert_called_once()


def test_unknown_provider_status(
    session, plan, service
):
    service.send_sms.return_value = {
        "ok": True,
        "uncertain": False,
        "status": "unexpected_status",
        "message_sid": MESSAGE_SID,
    }

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.send_state == SendState.CLAIMED
    assert result.error_code == "UNKNOWN_PROVIDER_STATUS"


@pytest.mark.parametrize(
    "state",
    [
        SendState.CLAIMED,
        SendState.SENT,
        SendState.DELIVERED,
        SendState.FAILED,
    ],
)
def test_already_dispatched(
    session, plan, service, state
):
    session.send_state = state

    result = dispatch(session, plan, service)

    assert result.ok is False
    assert result.error_code == "ALREADY_CLAIMED_OR_SENT"
    assert result.send_state == state

    service.send_sms.assert_not_called()


def test_duplicate_submission(session, plan, service):
    first = dispatch(session, plan, service)
    second = dispatch(session, plan, service)

    assert first.ok is True
    assert second.ok is False
    assert second.error_code == "ALREADY_CLAIMED_OR_SENT"

    service.send_sms.assert_called_once()


def test_no_retry_after_uncertain_submission(
    session, plan, service
):
    service.send_sms.return_value = {
        "ok": False,
        "uncertain": True,
        "error_code": "SUBMISSION_UNCERTAIN",
    }

    first = dispatch(session, plan, service)
    second = dispatch(session, plan, service)

    assert first.send_state == SendState.CLAIMED
    assert second.error_code == "ALREADY_CLAIMED_OR_SENT"

    service.send_sms.assert_called_once()

@pytest.mark.parametrize("status", ["queued", "delivered", "failed", "unexpected_status"])
def test_receipt_retained(session, plan, service, status):
    store = SMSReceiptStore()
    service.send_sms.return_value = {
        "ok": status != "failed",
        "status": status,
        "message_sid": MESSAGE_SID,
    }
    dispatch(session, plan, service, receipt_store=store)
    receipt = store.get_by_call(session.call_id)
    assert receipt is not None
    assert receipt.plan_revision == plan.plan_revision
    assert receipt.message_sid == MESSAGE_SID
    assert store.get_by_sid(MESSAGE_SID) == receipt


@pytest.mark.parametrize("sid", [None, "invalid"])
def test_invalid_provider_sid(session, plan, service, sid):
    store = SMSReceiptStore()
    service.send_sms.return_value["message_sid"] = sid
    result = dispatch(session, plan, service, receipt_store=store)
    assert not result.ok
    assert result.error_code == "INVALID_PROVIDER_MESSAGE_SID"
    assert session.send_state == SendState.CLAIMED
    assert store.count() == 0
    dispatch(session, plan, service, receipt_store=store)
    service.send_sms.assert_called_once()


def test_existing_receipt_blocks_submission(session, plan, service):
    store = SMSReceiptStore()
    store.save(SMSReceipt(session.call_id, plan.plan_revision, MESSAGE_SID))
    result = dispatch(session, plan, service, receipt_store=store)
    assert result.error_code == "RECEIPT_ALREADY_EXISTS"
    service.send_sms.assert_not_called()


def test_receipt_conflict(session, plan, service):
    store = SMSReceiptStore()
    original = SMSReceipt("other_call", plan.plan_revision, MESSAGE_SID)
    store.save(original)
    result = dispatch(session, plan, service, receipt_store=store)
    assert result.error_code == "RECEIPT_CONFLICT"
    assert session.send_state == SendState.CLAIMED
    assert store.get_by_sid(MESSAGE_SID) == original
    assert store.get_by_call(session.call_id) is None


def test_rejected_submission_has_no_receipt(session, plan, service):
    store = SMSReceiptStore()
    service.send_sms.return_value = {
        "ok": False, "uncertain": False, "error_code": "572006"
    }
    result = dispatch(session, plan, service, receipt_store=store)
    assert result.send_state == SendState.FAILED
    assert store.count() == 0


@pytest.fixture
def budget_bodies(session, plan):
    session.language = Language.HI
    plan.actionable_schemes[0].documents.optional = ["Optional document " * 40]
    session.action_plan = plan
    full = format_sms(plan, session.language)
    compact = format_sms(plan, session.language, compact=True)
    full_limit = analyze_sms(full)["segments"]
    compact_limit = analyze_sms(compact)["segments"]
    assert full_limit > compact_limit > 1
    return full, compact, full_limit, compact_limit


@pytest.mark.parametrize("allow", [False, True])
def test_budget_prefers_full(session, plan, service, budget_bodies, allow):
    full, _, limit, _ = budget_bodies
    result = dispatch(session, plan, service, max_segments=limit, allow_compact=allow)
    assert result.ok
    service.send_sms.assert_called_once_with(recipient=RECIPIENT, body=full, max_segments=limit)


def test_budget_uses_authorized_compact(session, plan, service, budget_bodies):
    _, compact, _, limit = budget_bodies
    store = SMSReceiptStore()
    before = plan.model_dump()
    result = dispatch(session, plan, service, max_segments=limit, allow_compact=True, receipt_store=store)
    assert result.ok and result.send_state == SendState.SENT
    service.send_sms.assert_called_once_with(recipient=RECIPIENT, body=compact, max_segments=limit)
    assert store.get_by_call(session.call_id).message_sid == MESSAGE_SID
    assert plan.model_dump() == before


@pytest.mark.parametrize("allow", [False, True])
def test_budget_rejects_when_no_permitted_body_fits(session, plan, service, budget_bodies, allow):
    _, _, _, limit = budget_bodies
    store = SMSReceiptStore()
    result = dispatch(session, plan, service, max_segments=limit - int(allow), allow_compact=allow, receipt_store=store)
    assert result.error_code == "SEGMENT_LIMIT_EXCEEDED"
    assert session.send_state == SendState.NOT_SENT
    assert store.count() == 0
    service.send_sms.assert_not_called()


@pytest.mark.parametrize("allow", [None, 1, "true"])
def test_invalid_compact_configuration(session, plan, service, allow):
    result = dispatch(session, plan, service, allow_compact=allow)
    assert result.error_code == "INVALID_COMPACT_CONFIGURATION"
    assert session.send_state == SendState.NOT_SENT
    service.send_sms.assert_not_called()


def test_compact_does_not_bypass_consent(session, plan, service, budget_bodies):
    session.consent_state = ConsentState.DECLINED
    result = dispatch(session, plan, service, allow_compact=True)
    assert result.error_code == "CONSENT_NOT_GRANTED"
    service.send_sms.assert_not_called()


def test_compact_does_not_bypass_duplicate_protection(session, plan, service, budget_bodies):
    _, _, _, limit = budget_bodies
    store = SMSReceiptStore()
    assert dispatch(session, plan, service, max_segments=limit, allow_compact=True, receipt_store=store).ok
    result = dispatch(session, plan, service, max_segments=limit, allow_compact=True, receipt_store=store)
    assert result.error_code == "ALREADY_CLAIMED_OR_SENT"
    service.send_sms.assert_called_once()
