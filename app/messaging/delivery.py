
import os
import re

from dotenv import load_dotenv
from requests.exceptions import RequestException
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from app.contracts import SendState, SessionState
from app.messaging.dispatcher import transition_send_state


TWILIO_STATUS_MAP = {
    "accepted": SendState.SENT,
    "scheduled": SendState.SENT,
    "queued": SendState.SENT,
    "sending": SendState.SENT,
    "sent": SendState.SENT,
    "delivered": SendState.DELIVERED,
    "undelivered": SendState.FAILED,
    "failed": SendState.FAILED,
    "canceled": SendState.FAILED,
}


def is_valid_message_sid(message_sid: str) -> bool:
    """Check whether a Message SID has a valid format."""

    return (
        isinstance(message_sid, str)
        and re.fullmatch(
            r"SM[0-9a-fA-F]{32}", message_sid
        ) is not None
    )


def map_twilio_status(
    status: str | None,
) -> SendState | None:
    """Convert a Twilio status into an application send state."""

    if not isinstance(status, str):
        return None

    return TWILIO_STATUS_MAP.get(status)


class TwilioDeliveryTracker:
    """Retrieve SMS delivery information from Twilio."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        client=None,
    ):
        if not account_sid or not auth_token:
            raise ValueError("Missing Twilio configuration.")

        self.client = (
            client if client is not None
            else Client(account_sid, auth_token)
        )

    @classmethod
    def from_env(cls):
        """Create the tracker using environment variables."""

        load_dotenv()

        return cls(
            account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
            auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
        )

    def fetch_status(self, message_sid: str) -> dict:
        """Fetch the latest status of an existing SMS."""

        if not is_valid_message_sid(message_sid):
            return {
                "ok": False,
                "error_code": "INVALID_MESSAGE_SID",
                "message": "Invalid SMS Message SID.",
            }

        try:
            message = self.client.messages(
                message_sid
            ).fetch()

            return {
                "ok": True,
                "message_sid": message.sid,
                "status": message.status,
                "error_code": message.error_code,
                "date_sent": (
                    message.date_sent.isoformat()
                    if message.date_sent is not None
                    else None
                ),
                "num_segments": message.num_segments,
                "price": message.price,
                "price_unit": message.price_unit,
            }

        except TwilioRestException as error:
            return {
                "ok": False,
                "error_code": str(error.code),
                "message": "Unable to retrieve SMS status.",
            }

        except (
            RequestException,
            TimeoutError,
            ConnectionError,
        ):
            return {
                "ok": False,
                "error_code": "STATUS_FETCH_FAILED",
                "message": "SMS status could not be retrieved.",
            }


def apply_delivery_update(
    session: SessionState,
    expected_message_sid: str,
    delivery_result: dict,
) -> dict:
    """Apply a delivery update to the corresponding session.

    The caller must supply the trusted Message SID associated
    with this session and serialize session state updates.
    """

    previous_state = session.send_state

    # 1. Reject failed status retrieval

    if delivery_result.get("ok") is not True:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "STATUS_FETCH_FAILED",
        }

    # 2. Validate the expected Message SID

    if not is_valid_message_sid(expected_message_sid):
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "INVALID_MESSAGE_SID",
        }

    # 3. Verify that the update belongs to the correct SMS

    if delivery_result.get("message_sid") != expected_message_sid:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "MESSAGE_SID_MISMATCH",
        }

    # 4. Ensure that dispatch has already been initiated

    if session.send_state == SendState.NOT_SENT:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "SMS_NOT_SUBMITTED",
        }

    # 5. Map the provider status

    new_state = map_twilio_status(
        delivery_result.get("status")
    )

    if new_state is None:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "UNKNOWN_PROVIDER_STATUS",
        }

    # 6. Apply the existing state-transition rules

    if not transition_send_state(session, new_state):
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "INVALID_STATE_TRANSITION",
        }

    # 7. Return the update result

    return {
        "ok": True,
        "updated": previous_state != session.send_state,
        "send_state": session.send_state,
        "error_code": None,
        "provider_error_code": delivery_result.get(
            "error_code"
        ),
    }
