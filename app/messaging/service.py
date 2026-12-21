
import os
import re

from dotenv import load_dotenv
from requests.exceptions import RequestException
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from app.messaging.segments import analyze_sms


class TwilioSMSService:
    """Low-level service for sending SMS through Twilio."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        sender: str,
        client=None,
    ):
        if not account_sid or not auth_token or not sender:
            raise ValueError("Missing Twilio configuration.")

        self.sender = sender
        self.client = (
            client if client is not None
            else Client(account_sid, auth_token)
        )

    @classmethod
    def from_env(cls):
        """Create the service using environment variables."""

        load_dotenv()

        return cls(
            account_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
            auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
            sender=os.getenv("TWILIO_PHONE_NUMBER", ""),
        )

    def send_sms(
        self,
        recipient: str,
        body: str,
        *,
        max_segments: int,
    ) -> dict:
        """Submit an SMS request to Twilio."""

        if not re.fullmatch(r"\+[1-9][0-9]{1,14}", recipient):
            return {
                "ok": False,
                "error_code": "INVALID_RECIPIENT",
                "message": "Invalid recipient phone number.",
            }

        if not body.strip():
            return {
                "ok": False,
                "error_code": "EMPTY_MESSAGE",
                "message": "SMS body cannot be empty.",
            }

        if max_segments < 1:
            raise ValueError("Maximum segments must be positive.")

        analysis = analyze_sms(body)

        if analysis["segments"] > max_segments:
            return {
                "ok": False,
                "error_code": "SEGMENT_LIMIT_EXCEEDED",
                "message": "SMS exceeds the allowed segment limit.",
                "analysis": analysis,
            }

        try:
            message = self.client.messages.create(
                body=body,
                to=recipient,
                from_=self.sender,
            )

            failed = message.status in {
                "failed", "undelivered", "canceled"
            }

            return {
                "ok": not failed,
                "uncertain": False,
                "message_sid": message.sid,
                "status": message.status,
                "error_code": message.error_code,
                "analysis": analysis,
            }

        except TwilioRestException as error:
            uncertain = not (
                error.status is not None
                and 400 <= error.status < 500
                and error.status != 408
            )

            return {
                "ok": False,
                "uncertain": uncertain,
                "error_code": str(error.code),
                "message": (
                    "SMS submission outcome is uncertain."
                    if uncertain
                    else "Twilio rejected the SMS request."
                ),
                "analysis": analysis,
            }

        except (RequestException, TimeoutError, ConnectionError):
            return {
                "ok": False,
                "uncertain": True,
                "error_code": "SUBMISSION_UNCERTAIN",
                "message": "SMS submission outcome is uncertain.",
                "analysis": analysis,
            }
