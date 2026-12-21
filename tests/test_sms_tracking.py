
from unittest.mock import Mock

import pytest

from app.contracts import (
    ActionPlanResult,
    ConsentState,
    SessionState,
    SendState,
)

from app.messaging.receipts import (
    SMSReceipt,
    SMSReceiptStore,
)

from app.messaging.delivery import TwilioDeliveryTracker
from app.messaging.tracking import refresh_delivery_status
from app.messaging.dispatcher import send_plan
from app.messaging.service import TwilioSMSService


MESSAGE_SID = "SM" + "a" * 32
OTHER_SID = "SM" + "b" * 32


@pytest.fixture
def session():
    return SessionState(
        call_id="test_call",
        send_state=SendState.SENT,
    )


@pytest.fixture
def receipt_store(session):
    store = SMSReceiptStore()

    store.save(
        SMSReceipt(
            call_id=session.call_id,
            plan_revision="test_revision",
            message_sid=MESSAGE_SID,
        )
    )

    return store


@pytest.fixture
def tracker():
    mock_tracker = Mock(spec=TwilioDeliveryTracker)

    mock_tracker.fetch_status.return_value = {
        "ok": True,
        "message_sid": MESSAGE_SID,
        "status": "delivered",
        "error_code": None,
        "num_segments": "2",
        "price": "-0.16",
        "price_unit": "USD",
    }

    return mock_tracker


def refresh(session, tracker, receipt_store):
    return refresh_delivery_status(
        session,
        tracker=tracker,
        receipt_store=receipt_store,
    )


# ---------------------------------------
# Successful tracking tests
# ---------------------------------------


def test_refresh_delivered(
    session, tracker, receipt_store
):
    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert result["updated"] is True
    assert session.send_state == SendState.DELIVERED

    tracker.fetch_status.assert_called_once_with(
        MESSAGE_SID
    )


def test_refresh_metadata(
    session, tracker, receipt_store
):
    result = refresh(session, tracker, receipt_store)

    assert result["plan_revision"] == "test_revision"
    assert result["provider_status"] == "delivered"
    assert result["num_segments"] == "2"
    assert result["price"] == "-0.16"
    assert result["price_unit"] == "USD"


@pytest.mark.parametrize(
    "status",
    ["accepted", "queued", "sending", "sent", "scheduled"],
)
def test_refresh_pending_status(
    session, tracker, receipt_store, status
):
    tracker.fetch_status.return_value["status"] = status

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert result["updated"] is False
    assert session.send_state == SendState.SENT


@pytest.mark.parametrize(
    "status",
    ["failed", "undelivered", "canceled"],
)
def test_refresh_failed_status(
    session, tracker, receipt_store, status
):
    tracker.fetch_status.return_value["status"] = status

    tracker.fetch_status.return_value[
        "error_code"
    ] = 30003

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert result["updated"] is True
    assert session.send_state == SendState.FAILED
    assert result["provider_error_code"] == 30003


def test_refresh_claimed_session(
    session, tracker, receipt_store
):
    session.send_state = SendState.CLAIMED

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert session.send_state == SendState.DELIVERED


def test_repeated_delivery_update(
    session, tracker, receipt_store
):
    first = refresh(session, tracker, receipt_store)
    second = refresh(session, tracker, receipt_store)

    assert first["updated"] is True
    assert second["ok"] is True
    assert second["updated"] is False

    assert session.send_state == SendState.DELIVERED


# ---------------------------------------
# Missing receipt and submission tests
# ---------------------------------------


def test_refresh_before_submission(
    session, tracker, receipt_store
):
    session.send_state = SendState.NOT_SENT

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "SMS_NOT_SUBMITTED"
    assert result["updated"] is False

    tracker.fetch_status.assert_not_called()


def test_refresh_missing_receipt(
    session, tracker
):
    empty_store = SMSReceiptStore()

    result = refresh(session, tracker, empty_store)

    assert result["ok"] is False
    assert result["error_code"] == "RECEIPT_NOT_FOUND"
    assert session.send_state == SendState.SENT

    tracker.fetch_status.assert_not_called()


def test_refresh_different_call(
    session, tracker, receipt_store
):
    session.call_id = "different_call"

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "RECEIPT_NOT_FOUND"

    tracker.fetch_status.assert_not_called()


# ---------------------------------------
# Provider error tests
# ---------------------------------------


@pytest.mark.parametrize(
    "error_code",
    ["20404", "STATUS_FETCH_FAILED"],
)
def test_refresh_fetch_failure(
    session, tracker, receipt_store, error_code
):
    tracker.fetch_status.return_value = {
        "ok": False,
        "error_code": error_code,
    }

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == error_code
    assert session.send_state == SendState.SENT


def test_refresh_failure_without_error_code(
    session, tracker, receipt_store
):
    tracker.fetch_status.return_value = {
        "ok": False,
    }

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "STATUS_FETCH_FAILED"
    assert session.send_state == SendState.SENT


def test_refresh_mismatched_sid(
    session, tracker, receipt_store
):
    tracker.fetch_status.return_value[
        "message_sid"
    ] = OTHER_SID

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "MESSAGE_SID_MISMATCH"
    assert session.send_state == SendState.SENT


def test_refresh_unknown_status(
    session, tracker, receipt_store
):
    tracker.fetch_status.return_value[
        "status"
    ] = "unknown"

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "UNKNOWN_PROVIDER_STATUS"
    assert session.send_state == SendState.SENT


# ---------------------------------------
# Receipt change protection tests
# ---------------------------------------


def test_receipt_removed_during_fetch(
    session, tracker, receipt_store
):
    def mock_fetch(message_sid):
        receipt_store.remove(session.call_id)

        return {
            "ok": True,
            "message_sid": message_sid,
            "status": "delivered",
        }

    tracker.fetch_status.side_effect = mock_fetch

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "RECEIPT_CHANGED"
    assert session.send_state == SendState.SENT


def test_receipt_replaced_during_fetch(
    session, tracker, receipt_store
):
    def mock_fetch(message_sid):
        receipt_store.remove(session.call_id)

        receipt_store.save(
            SMSReceipt(
                call_id=session.call_id,
                plan_revision="new_revision",
                message_sid=OTHER_SID,
            )
        )

        return {
            "ok": True,
            "message_sid": message_sid,
            "status": "delivered",
        }

    tracker.fetch_status.side_effect = mock_fetch

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "RECEIPT_CHANGED"
    assert session.send_state == SendState.SENT


# ---------------------------------------
# State and metadata preservation tests
# ---------------------------------------


def test_refresh_rejects_backward_transition(
    session, tracker, receipt_store
):
    session.send_state = SendState.DELIVERED

    tracker.fetch_status.return_value["status"] = "queued"

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is False
    assert result["error_code"] == "INVALID_STATE_TRANSITION"
    assert session.send_state == SendState.DELIVERED


def test_refresh_missing_optional_metadata(
    session, tracker, receipt_store
):
    tracker.fetch_status.return_value = {
        "ok": True,
        "message_sid": MESSAGE_SID,
        "status": "delivered",
    }

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert result["num_segments"] is None
    assert result["price"] is None
    assert result["price_unit"] is None


def test_refresh_preserves_original_plan_revision(
    session, tracker, receipt_store
):
    session.action_plan = ActionPlanResult(
        ok=True,
        plan_revision="new_revision",
        disclaimer="Test disclaimer.",
    )

    result = refresh(session, tracker, receipt_store)

    assert result["ok"] is True
    assert result["plan_revision"] == "test_revision"

    assert session.action_plan.plan_revision == (
        "new_revision"
    )


# ---------------------------------------
# Integrated dispatch and tracking test
# ---------------------------------------


def test_dispatch_to_delivery_workflow(tracker):
    plan = ActionPlanResult.model_validate({
        "ok": True,
        "plan_revision": "test_revision",
        "disclaimer": (
            "Preliminary guidance only; "
            "not an official government approval."
        ),
        "actionable_schemes": [
            {
                "scheme_id": "example_scheme",
                "rule_version": "1.0",
                "localized_names": {
                    "en": "Example Scheme",
                },
                "application_status": "open",
                "application_link": "https://example.gov.in/",
                "documents": {
                    "mandatory": ["Income Certificate"],
                    "optional": [],
                },
                "offline_steps": [],
                "sources": [],
            }
        ],
        "follow_up_needed": [],
    })

    session = SessionState(
        call_id="integration_test_call",
        recipient_verified=True,
        consent_state=ConsentState.GRANTED,
        action_plan=plan,
        consented_plan_revision=plan.plan_revision,
    )

    store = SMSReceiptStore()

    service = Mock(spec=TwilioSMSService)

    service.send_sms.return_value = {
        "ok": True,
        "uncertain": False,
        "message_sid": MESSAGE_SID,
        "status": "queued",
        "error_code": None,
    }

    # Submit the SMS

    submission = send_plan(
        session,
        plan,
        recipient="+919876543210",
        service=service,
        max_segments=10,
        receipt_store=store,
    )

    assert submission.ok is True
    assert session.send_state == SendState.SENT

    # Verify receipt retention

    receipt = store.get_by_call(session.call_id)

    assert receipt is not None
    assert receipt.message_sid == MESSAGE_SID
    assert receipt.plan_revision == plan.plan_revision

    # Refresh delivery status

    delivery = refresh(session, tracker, store)

    assert delivery["ok"] is True
    assert delivery["updated"] is True
    assert session.send_state == SendState.DELIVERED

    # Prevent duplicate submission

    duplicate = send_plan(
        session,
        plan,
        recipient="+919876543210",
        service=service,
        max_segments=10,
        receipt_store=store,
    )

    assert duplicate.ok is False

    assert duplicate.error_code == (
        "ALREADY_CLAIMED_OR_SENT"
    )

    service.send_sms.assert_called_once()

    tracker.fetch_status.assert_called_once_with(
        MESSAGE_SID
    )
