import re

from app.contracts import (
    ActionPlanResult,
    ConsentState,
    SendPlanResult,
    SendState,
    SessionState,
)

from app.messaging.formatter import format_sms
from app.messaging.receipts import SMSReceipt, SMSReceiptStore
from app.messaging.segments import analyze_sms
from app.messaging.service import TwilioSMSService


def validate_dispatch(
    session: SessionState,
    plan: ActionPlanResult,
) -> str | None:
    """Return an error code if SMS dispatch is not permitted."""

    if not session.recipient_verified:
        return "RECIPIENT_NOT_VERIFIED"

    if session.consent_state != ConsentState.GRANTED:
        return "CONSENT_NOT_GRANTED"

    if session.action_plan is None:
        return "NO_ACTION_PLAN"

    if plan != session.action_plan:
        return "PLAN_MISMATCH"

    if session.consented_plan_revision != plan.plan_revision:
        return "CONSENT_REVISION_MISMATCH"

    if session.send_state != SendState.NOT_SENT:
        return "ALREADY_CLAIMED_OR_SENT"

    if not plan.ok:
        return "INVALID_ACTION_PLAN"

    if not plan.actionable_schemes:
        return "NO_ACTIONABLE_SCHEMES"

    if not session.can_dispatch_sms():
        return "DISPATCH_NOT_ALLOWED"

    return None


ALLOWED_TRANSITIONS = {
    SendState.NOT_SENT: {
        SendState.CLAIMED,
    },
    SendState.CLAIMED: {
        SendState.SENT,
        SendState.DELIVERED,
        SendState.FAILED,
    },
    SendState.SENT: {
        SendState.DELIVERED,
        SendState.FAILED,
    },
    SendState.DELIVERED: set(),
    SendState.FAILED: set(),
}


def transition_send_state(
    session: SessionState,
    new_state: SendState,
) -> bool:
    """Apply an allowed SMS state transition."""

    current_state = session.send_state

    if current_state == new_state:
        return True

    if new_state not in ALLOWED_TRANSITIONS[current_state]:
        return False

    session.send_state = new_state
    return True


def claim_dispatch(
    session: SessionState,
    plan: ActionPlanResult,
) -> str | None:
    """Validate and claim within a serialized session operation."""

    error = validate_dispatch(session, plan)

    if error is not None:
        return error

    if not transition_send_state(session, SendState.CLAIMED):
        return "DISPATCH_CLAIM_FAILED"

    return None


def build_result(
    session: SessionState,
    plan: ActionPlanResult,
    *,
    ok: bool,
    error_code: str | None = None,
    message: str | None = None,
) -> SendPlanResult:
    """Build the shared messaging response."""

    return SendPlanResult(
        ok=ok,
        send_state=session.send_state,
        plan_revision=plan.plan_revision,
        error_code=error_code,
        message=message,
    )


def send_plan(
    session: SessionState,
    plan: ActionPlanResult,
    *,
    recipient: str,
    service: TwilioSMSService,
    max_segments: int,
    receipt_store: SMSReceiptStore,
    allow_compact: bool = False,
) -> SendPlanResult:
    """Validate, format, claim and submit an application plan.

    The caller must supply a trusted recipient and serialize
    dispatch with relevant session updates.
    """

    # 1. Validate consent and application plan

    error = validate_dispatch(session, plan)

    if error is not None:
        return build_result(
            session,
            plan,
            ok=False,
            error_code=error,
            message="SMS dispatch is not permitted.",
        )

    # 2. Validate recipient format

    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", recipient):
        return build_result(
            session,
            plan,
            ok=False,
            error_code="INVALID_RECIPIENT",
            message="Invalid recipient phone number.",
        )

    # 3. Validate segment configuration

    if (
        type(max_segments) is not int
        or max_segments < 1
    ):
        return build_result(
            session,
            plan,
            ok=False,
            error_code="INVALID_SEGMENT_LIMIT",
            message="Invalid SMS segment configuration.",
        )

    if type(allow_compact) is not bool:
        return build_result(
            session, plan, ok=False,
            error_code="INVALID_COMPACT_CONFIGURATION",
            message="Invalid compact SMS configuration.",
        )

    # 4. Format the SMS

    try:
        body = format_sms(plan, session.language)
        analysis = analyze_sms(body)
        if analysis["segments"] > max_segments and allow_compact:
            body = format_sms(plan, session.language, compact=True)
            analysis = analyze_sms(body)

    except ValueError:
        return build_result(
            session,
            plan,
            ok=False,
            error_code="SMS_FORMATTING_FAILED",
            message="Unable to prepare the SMS.",
        )

    # 5. Check the estimated segment count

    if analysis["segments"] > max_segments:
        return build_result(
            session,
            plan,
            ok=False,
            error_code="SEGMENT_LIMIT_EXCEEDED",
            message="SMS exceeds the allowed segment limit.",
        )

    # 6. Check for a previously retained receipt

    if receipt_store.get_by_call(session.call_id) is not None:
        return build_result(
            session, plan, ok=False,
            error_code="RECEIPT_ALREADY_EXISTS",
            message="An SMS receipt already exists for this call.",
        )

    # Claim dispatch before calling Twilio

    error = claim_dispatch(session, plan)

    if error is not None:
        return build_result(
            session,
            plan,
            ok=False,
            error_code=error,
            message="Unable to claim SMS dispatch.",
        )

    # 7. Submit the SMS

    result = service.send_sms(
        recipient=recipient,
        body=body,
        max_segments=max_segments,
    )

    # 8. Retain the provider receipt before processing the status

    message_sid = result.get("message_sid")

    if message_sid is not None or result.get("ok") is True:
        try:
            receipt = SMSReceipt(
                call_id=session.call_id,
                plan_revision=plan.plan_revision,
                message_sid=message_sid,
            )
        except ValueError:
            return build_result(
                session, plan, ok=False,
                error_code="INVALID_PROVIDER_MESSAGE_SID",
                message="SMS tracking could not be confirmed.",
            )

        if not receipt_store.save(receipt):
            return build_result(
                session, plan, ok=False,
                error_code="RECEIPT_CONFLICT",
                message="SMS receipt association could not be confirmed.",
            )

    # Handle uncertain submission

    if result.get("uncertain", False):
        return build_result(
            session,
            plan,
            ok=False,
            error_code="SUBMISSION_UNCERTAIN",
            message="SMS submission could not be confirmed.",
        )

    # 9. Handle confirmed failure

    if not result["ok"]:
        transition_send_state(session, SendState.FAILED)

        error_code = result.get("error_code")

        return build_result(
            session,
            plan,
            ok=False,
            error_code=(
                str(error_code)
                if error_code is not None
                else "SMS_FAILED"
            ),
            message="SMS submission failed.",
        )

    # 10. Handle confirmed delivery

    status = result.get("status")

    if status == "delivered":
        transition_send_state(session, SendState.DELIVERED)

        return build_result(
            session,
            plan,
            ok=True,
            message="SMS delivery confirmed.",
        )

    # 11. Handle accepted submission

    if status in {
        "accepted",
        "queued",
        "sending",
        "sent",
        "scheduled",
    }:
        transition_send_state(session, SendState.SENT)

        return build_result(
            session,
            plan,
            ok=True,
            message="SMS submitted; delivery not yet confirmed.",
        )

    # 12. Handle unexpected provider status

    return build_result(
        session,
        plan,
        ok=False,
        error_code="UNKNOWN_PROVIDER_STATUS",
        message="SMS submission status could not be confirmed.",
    )
