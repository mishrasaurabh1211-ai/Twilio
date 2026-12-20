
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from requests.exceptions import Timeout, ConnectionError
from twilio.base.exceptions import TwilioRestException

from app.contracts import SessionState, SendState

from app.messaging.delivery import (
    is_valid_message_sid,
    map_twilio_status,
    TwilioDeliveryTracker,
    apply_delivery_update,
)


MESSAGE_SID = "SM" + "a" * 32
OTHER_SID = "SM" + "b" * 32


@pytest.fixture
def client():
    return Mock()


@pytest.fixture
def tracker(client):
    return TwilioDeliveryTracker(
        account_sid="test_account",
        auth_token="test_token",
        client=client,
    )


@pytest.fixture
def session():
    return SessionState(
        call_id="test_call",
        send_state=SendState.SENT,
    )


def make_delivery_result(
    status="delivered",
    message_sid=MESSAGE_SID,
    error_code=None,
):
    return {
        "ok": True,
        "message_sid": message_sid,
        "status": status,
        "error_code": error_code,
    }


# ---------------------------------------
# Message SID validation tests
# ---------------------------------------


@pytest.mark.parametrize(
    "sid",
    [
        "SM" + "a" * 32,
        "SM" + "A" * 32,
        "SM" + "1" * 32,
    ],
)
def test_valid_message_sid(sid):
    assert is_valid_message_sid(sid) is True


@pytest.mark.parametrize(
    "sid",
    [
        "",
        None,
        123,
        "invalid",
        "SM123",
        "SM" + "z" * 32,
        "AC" + "a" * 32,
    ],
)
def test_invalid_message_sid(sid):
    assert is_valid_message_sid(sid) is False


# ---------------------------------------
# Provider status mapping tests
# ---------------------------------------


@pytest.mark.parametrize(
    "status, expected",
    [
        ("accepted", SendState.SENT),
        ("scheduled", SendState.SENT),
        ("queued", SendState.SENT),
        ("sending", SendState.SENT),
        ("sent", SendState.SENT),
        ("delivered", SendState.DELIVERED),
        ("undelivered", SendState.FAILED),
        ("failed", SendState.FAILED),
        ("canceled", SendState.FAILED),
    ],
)
def test_status_mapping(status, expected):
    assert map_twilio_status(status) == expected


@pytest.mark.parametrize(
    "status",
    ["unknown", "", None, 123],
)
def test_unknown_status_mapping(status):
    assert map_twilio_status(status) is None


# ---------------------------------------
# Delivery tracker tests
# ---------------------------------------


def test_fetch_delivery_status(tracker, client):
    message = Mock()

    message.sid = MESSAGE_SID
    message.status = "delivered"
    message.error_code = None
    message.date_sent = datetime(
        2026, 12, 19, 15, 58, 14,
        tzinfo=timezone.utc,
    )
    message.num_segments = "1"
    message.price = "-0.08"
    message.price_unit = "USD"

    client.messages.return_value.fetch.return_value = (
        message
    )

    result = tracker.fetch_status(MESSAGE_SID)

    assert result["ok"] is True
    assert result["message_sid"] == MESSAGE_SID
    assert result["status"] == "delivered"
    assert result["error_code"] is None

    assert result["date_sent"] == (
        "2026-12-19T15:58:14+00:00"
    )

    assert result["num_segments"] == "1"
    assert result["price"] == "-0.08"
    assert result["price_unit"] == "USD"

    client.messages.assert_called_once_with(MESSAGE_SID)

    client.messages.return_value.fetch.assert_called_once()


def test_fetch_missing_optional_metadata(tracker, client):
    message = Mock()

    message.sid = MESSAGE_SID
    message.status = "queued"
    message.error_code = None
    message.date_sent = None
    message.num_segments = None
    message.price = None
    message.price_unit = None

    client.messages.return_value.fetch.return_value = (
        message
    )

    result = tracker.fetch_status(MESSAGE_SID)

    assert result["ok"] is True
    assert result["status"] == "queued"
    assert result["date_sent"] is None
    assert result["num_segments"] is None
    assert result["price"] is None
    assert result["price_unit"] is None


def test_fetch_invalid_sid(tracker, client):
    result = tracker.fetch_status("invalid")

    assert result["ok"] is False
    assert result["error_code"] == "INVALID_MESSAGE_SID"

    client.messages.assert_not_called()


def test_fetch_twilio_error(tracker, client):
    client.messages.return_value.fetch.side_effect = (
        TwilioRestException(
            status=404,
            uri="/Messages/test",
            msg="Message not found",
            code=20404,
        )
    )

    result = tracker.fetch_status(MESSAGE_SID)

    assert result["ok"] is False
    assert result["error_code"] == "20404"


@pytest.mark.parametrize(
    "error",
    [
        Timeout("Request timed out"),
        ConnectionError("Connection failed"),
        TimeoutError("Request timed out"),
    ],
)
def test_fetch_network_error(tracker, client, error):
    client.messages.return_value.fetch.side_effect = error

    result = tracker.fetch_status(MESSAGE_SID)

    assert result["ok"] is False
    assert result["error_code"] == "STATUS_FETCH_FAILED"


@pytest.mark.parametrize(
    "account_sid, auth_token",
    [
        ("", "test_token"),
        ("test_account", ""),
        ("", ""),
    ],
)
def test_missing_configuration(account_sid, auth_token):
    with pytest.raises(
        ValueError,
        match="Missing Twilio configuration",
    ):
        TwilioDeliveryTracker(
            account_sid=account_sid,
            auth_token=auth_token,
            client=Mock(),
        )


def test_tracker_from_env(monkeypatch):
    monkeypatch.setenv(
        "TWILIO_ACCOUNT_SID",
        "test_account",
    )

    monkeypatch.setenv(
        "TWILIO_AUTH_TOKEN",
        "test_token",
    )

    mock_client = Mock()

    monkeypatch.setattr(
        "app.messaging.delivery.Client",
        mock_client,
    )

    tracker = TwilioDeliveryTracker.from_env()

    mock_client.assert_called_once_with(
        "test_account",
        "test_token",
    )

    assert tracker.client is mock_client.return_value


# ---------------------------------------
# Delivery state update tests
# ---------------------------------------


def test_apply_delivered_status(session):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result("delivered"),
    )

    assert result["ok"] is True
    assert result["updated"] is True
    assert result["send_state"] == SendState.DELIVERED
    assert session.send_state == SendState.DELIVERED


@pytest.mark.parametrize(
    "status",
    ["failed", "undelivered", "canceled"],
)
def test_apply_failed_status(session, status):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result(
            status,
            error_code=30003,
        ),
    )

    assert result["ok"] is True
    assert result["updated"] is True
    assert session.send_state == SendState.FAILED
    assert result["provider_error_code"] == 30003


def test_apply_queued_status(session):
    session.send_state = SendState.CLAIMED

    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result("queued"),
    )

    assert result["ok"] is True
    assert result["updated"] is True
    assert session.send_state == SendState.SENT


def test_apply_unchanged_status(session):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result("sent"),
    )

    assert result["ok"] is True
    assert result["updated"] is False
    assert session.send_state == SendState.SENT


def test_apply_fetch_failure(session):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        {
            "ok": False,
            "error_code": "STATUS_FETCH_FAILED",
        },
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "STATUS_FETCH_FAILED"
    assert session.send_state == SendState.SENT


def test_apply_invalid_expected_sid(session):
    result = apply_delivery_update(
        session,
        "invalid",
        make_delivery_result(),
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "INVALID_MESSAGE_SID"
    assert session.send_state == SendState.SENT


def test_apply_mismatched_sid(session):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result(
            message_sid=OTHER_SID,
        ),
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "MESSAGE_SID_MISMATCH"
    assert session.send_state == SendState.SENT


def test_apply_before_submission(session):
    session.send_state = SendState.NOT_SENT

    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result(),
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "SMS_NOT_SUBMITTED"
    assert session.send_state == SendState.NOT_SENT


def test_apply_unknown_status(session):
    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result("unknown"),
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "UNKNOWN_PROVIDER_STATUS"
    assert session.send_state == SendState.SENT


@pytest.mark.parametrize(
    "current_state, incoming_status",
    [
        (SendState.DELIVERED, "queued"),
        (SendState.DELIVERED, "sent"),
        (SendState.DELIVERED, "failed"),
        (SendState.FAILED, "queued"),
        (SendState.FAILED, "delivered"),
    ],
)
def test_reject_invalid_state_transition(
    session,
    current_state,
    incoming_status,
):
    session.send_state = current_state

    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result(incoming_status),
    )

    assert result["ok"] is False
    assert result["updated"] is False
    assert result["error_code"] == "INVALID_STATE_TRANSITION"
    assert session.send_state == current_state


@pytest.mark.parametrize(
    "state, status",
    [
        (SendState.DELIVERED, "delivered"),
        (SendState.FAILED, "failed"),
    ],
)
def test_repeated_terminal_status(session, state, status):
    session.send_state = state

    result = apply_delivery_update(
        session,
        MESSAGE_SID,
        make_delivery_result(status),
    )

    assert result["ok"] is True
    assert result["updated"] is False
    assert session.send_state == state
