
from app.contracts import SessionState, SendState

from app.messaging.delivery import (
    TwilioDeliveryTracker,
    apply_delivery_update,
)

from app.messaging.receipts import SMSReceiptStore


def refresh_delivery_status(
    session: SessionState,
    *,
    tracker: TwilioDeliveryTracker,
    receipt_store: SMSReceiptStore,
) -> dict:
    """Refresh the delivery status of a session's SMS.

    The caller must serialize this operation with other
    updates to the same session.
    """

    # 1. Ensure that dispatch has been initiated

    if session.send_state == SendState.NOT_SENT:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "SMS_NOT_SUBMITTED",
        }

    # 2. Retrieve the trusted receipt

    receipt = receipt_store.get_by_call(
        session.call_id
    )

    if receipt is None:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "RECEIPT_NOT_FOUND",
        }

    # 3. Fetch the latest status from Twilio

    delivery_result = tracker.fetch_status(
        receipt.message_sid
    )

    # 4. Handle retrieval failure

    if delivery_result.get("ok") is not True:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": (
                delivery_result.get("error_code")
                or "STATUS_FETCH_FAILED"
            ),
        }

    # 5. Ensure the receipt has not changed during retrieval

    current_receipt = receipt_store.get_by_call(
        session.call_id
    )

    if current_receipt != receipt:
        return {
            "ok": False,
            "updated": False,
            "send_state": session.send_state,
            "error_code": "RECEIPT_CHANGED",
        }

    # 6. Safely apply the delivery update

    result = apply_delivery_update(
        session=session,
        expected_message_sid=receipt.message_sid,
        delivery_result=delivery_result,
    )

    # 7. Include submission metadata

    result["plan_revision"] = receipt.plan_revision
    result["provider_status"] = delivery_result.get(
        "status"
    )
    result["num_segments"] = delivery_result.get(
        "num_segments"
    )
    result["price"] = delivery_result.get("price")
    result["price_unit"] = delivery_result.get(
        "price_unit"
    )

    return result
