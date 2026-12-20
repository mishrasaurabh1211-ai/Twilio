
import re

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from threading import Lock


@dataclass(frozen=True, slots=True)
class SMSReceipt:
    """Metadata associated with a submitted SMS."""

    call_id: str
    plan_revision: str
    message_sid: str

    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def __post_init__(self):
        if not self.call_id:
            raise ValueError("Call ID is required.")

        if not self.plan_revision:
            raise ValueError("Plan revision is required.")

        if not isinstance(self.message_sid, str) or not re.fullmatch(
            r"SM[0-9a-fA-F]{32}", self.message_sid
        ):
            raise ValueError("Invalid Message SID.")


class SMSReceiptStore:
    """Thread-safe, in-memory SMS receipt storage."""

    def __init__(self):
        self._by_call = {}
        self._by_sid = {}
        self._lock = Lock()

    def save(self, receipt: SMSReceipt) -> bool:
        """Store a receipt without overwriting another submission."""

        with self._lock:
            existing_call = self._by_call.get(receipt.call_id)
            existing_sid = self._by_sid.get(receipt.message_sid)

            if existing_call is not None:
                return (
                    existing_call.message_sid == receipt.message_sid
                    and existing_call.plan_revision == receipt.plan_revision
                )

            if existing_sid is not None:
                return False

            self._by_call[receipt.call_id] = receipt
            self._by_sid[receipt.message_sid] = receipt

            return True

    def get_by_call(self, call_id: str) -> SMSReceipt | None:
        """Retrieve a receipt using its call ID."""

        with self._lock:
            return self._by_call.get(call_id)

    def get_by_sid(self, message_sid: str) -> SMSReceipt | None:
        """Retrieve a receipt using its Message SID."""

        with self._lock:
            return self._by_sid.get(message_sid)

    def remove(self, call_id: str) -> bool:
        """Remove a receipt from both indexes."""

        with self._lock:
            receipt = self._by_call.pop(call_id, None)

            if receipt is None:
                return False

            self._by_sid.pop(receipt.message_sid, None)

            return True

    def prune_expired(self, ttl_seconds: int) -> int:
        """Remove receipts older than the configured lifetime."""

        if type(ttl_seconds) is not int or ttl_seconds < 1:
            raise ValueError("Receipt TTL must be positive.")

        cutoff = datetime.now(timezone.utc) - timedelta(
            seconds=ttl_seconds
        )

        with self._lock:
            expired = [
                call_id
                for call_id, receipt in self._by_call.items()
                if receipt.created_at < cutoff
            ]

            for call_id in expired:
                receipt = self._by_call.pop(call_id)
                self._by_sid.pop(receipt.message_sid, None)

            return len(expired)

    def count(self) -> int:
        """Return the number of stored receipts."""

        with self._lock:
            return len(self._by_call)
