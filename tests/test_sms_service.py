
from unittest.mock import Mock, patch

import pytest
from requests.exceptions import Timeout, ConnectionError
from twilio.base.exceptions import TwilioRestException

from app.messaging.service import TwilioSMSService


RECIPIENT = "+919876543210"
SENDER = "+15005550006"


@pytest.fixture
def mock_client():
    return Mock()


@pytest.fixture
def service(mock_client):
    return TwilioSMSService(
        account_sid="test_account_sid",
        auth_token="test_auth_token",
        sender=SENDER,
        client=mock_client,
    )


def mock_response(mock_client, status="queued", error_code=None):
    mock_client.messages.create.return_value = Mock(
        sid="SM_test_message",
        status=status,
        error_code=error_code,
    )


def test_successful_submission(service, mock_client):
    mock_response(mock_client)

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is True
    assert result["status"] == "queued"
    assert result["message_sid"] == "SM_test_message"
    assert result["error_code"] is None
    assert result["analysis"]["segments"] == 1

    mock_client.messages.create.assert_called_once_with(
        body="Hello World",
        to=RECIPIENT,
        from_=SENDER,
    )


def test_delivered_status(service, mock_client):
    mock_response(mock_client, status="delivered")

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is True
    assert result["status"] == "delivered"


@pytest.mark.parametrize(
    "status", ["failed", "undelivered", "canceled"]
)
def test_failed_status(service, mock_client, status):
    mock_response(
        mock_client, status=status, error_code=30003
    )

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is False
    assert result["status"] == status
    assert result["error_code"] == 30003


@pytest.mark.parametrize(
    "recipient",
    [
        "",
        "9876543210",
        "919876543210",
        "+91ABC1234567",
        "+0123456789",
    ],
)
def test_invalid_recipient(service, mock_client, recipient):
    result = service.send_sms(
        recipient, "Hello World", max_segments=3
    )

    assert result["ok"] is False
    assert result["error_code"] == "INVALID_RECIPIENT"

    mock_client.messages.create.assert_not_called()


@pytest.mark.parametrize("body", ["", "   ", "\n"])
def test_empty_message(service, mock_client, body):
    result = service.send_sms(
        RECIPIENT, body, max_segments=3
    )

    assert result["ok"] is False
    assert result["error_code"] == "EMPTY_MESSAGE"

    mock_client.messages.create.assert_not_called()


def test_segment_limit_exceeded(service, mock_client):
    result = service.send_sms(
        RECIPIENT, "A" * 161, max_segments=1
    )

    assert result["ok"] is False
    assert result["error_code"] == "SEGMENT_LIMIT_EXCEEDED"
    assert result["analysis"]["segments"] == 2

    mock_client.messages.create.assert_not_called()


def test_unicode_segment_limit(service, mock_client):
    result = service.send_sms(
        RECIPIENT, "অ" * 71, max_segments=1
    )

    assert result["ok"] is False
    assert result["error_code"] == "SEGMENT_LIMIT_EXCEEDED"
    assert result["analysis"]["encoding"] == "Unicode"
    assert result["analysis"]["segments"] == 2

    mock_client.messages.create.assert_not_called()


def test_exact_segment_limit(service, mock_client):
    mock_response(mock_client)

    result = service.send_sms(
        RECIPIENT, "A" * 306, max_segments=2
    )

    assert result["ok"] is True
    assert result["analysis"]["segments"] == 2

    mock_client.messages.create.assert_called_once()


@pytest.mark.parametrize("limit", [0, -1])
def test_invalid_segment_limit(service, mock_client, limit):
    with pytest.raises(
        ValueError,
        match="Maximum segments must be positive",
    ):
        service.send_sms(
            RECIPIENT, "Hello World", max_segments=limit
        )

    mock_client.messages.create.assert_not_called()


def test_twilio_trial_error(service, mock_client):
    mock_client.messages.create.side_effect = (
        TwilioRestException(
            status=400,
            uri="/Messages.json",
            msg="Trial accounts require predefined templates.",
            code=572006,
        )
    )

    result = service.send_sms(
        RECIPIENT,
        "Custom application guidance",
        max_segments=3,
    )

    assert result["ok"] is False
    assert result["error_code"] == "572006"
    assert result["message"] == "Twilio rejected the SMS request."

    mock_client.messages.create.assert_called_once()


@pytest.mark.parametrize(
    "account_sid, auth_token, sender",
    [
        ("", "test_token", SENDER),
        ("test_sid", "", SENDER),
        ("test_sid", "test_token", ""),
    ],
)
def test_missing_configuration(account_sid, auth_token, sender):
    with pytest.raises(
        ValueError,
        match="Missing Twilio configuration",
    ):
        TwilioSMSService(
            account_sid=account_sid,
            auth_token=auth_token,
            sender=sender,
        )


def test_from_env(monkeypatch):
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "test_sid")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test_token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", SENDER)

    with patch("app.messaging.service.load_dotenv"):
        with patch("app.messaging.service.Client") as client:
            service = TwilioSMSService.from_env()

            client.assert_called_once_with(
                "test_sid", "test_token"
            )

            assert service.sender == SENDER
            assert service.client is client.return_value


# Tests for uncertain submission outcomes


@pytest.mark.parametrize(
    "exception",
    [
        Timeout("Request timed out"),
        ConnectionError("Connection failed"),
        TimeoutError("Operation timed out"),
    ],
)
def test_uncertain_network_failure(
    service, mock_client, exception
):
    mock_client.messages.create.side_effect = exception

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is False
    assert result["uncertain"] is True
    assert result["error_code"] == "SUBMISSION_UNCERTAIN"

    mock_client.messages.create.assert_called_once()


@pytest.mark.parametrize("status", [408, 500, 502, 503, 504])
def test_uncertain_twilio_error(
    service, mock_client, status
):
    mock_client.messages.create.side_effect = (
        TwilioRestException(
            status=status,
            uri="/Messages.json",
            msg="Simulated provider error.",
            code=20000,
        )
    )

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is False
    assert result["uncertain"] is True

    mock_client.messages.create.assert_called_once()


def test_confirmed_twilio_rejection(service, mock_client):
    mock_client.messages.create.side_effect = (
        TwilioRestException(
            status=400,
            uri="/Messages.json",
            msg="Trial restriction.",
            code=572006,
        )
    )

    result = service.send_sms(
        RECIPIENT, "Custom SMS", max_segments=3
    )

    assert result["ok"] is False
    assert result["uncertain"] is False
    assert result["error_code"] == "572006"

    mock_client.messages.create.assert_called_once()


def test_accepted_submission_not_uncertain(
    service, mock_client
):
    mock_response(mock_client, status="queued")

    result = service.send_sms(
        RECIPIENT, "Hello World", max_segments=3
    )

    assert result["ok"] is True
    assert result["uncertain"] is False
    assert result["status"] == "queued"
