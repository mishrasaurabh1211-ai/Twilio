
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone, timedelta

import pytest

from app.messaging.receipts import (
    SMSReceipt,
    SMSReceiptStore,
)


MESSAGE_SID = "SM" + "a" * 32
OTHER_SID = "SM" + "b" * 32


@pytest.fixture
def store():
    return SMSReceiptStore()


@pytest.fixture
def receipt():
    return SMSReceipt(
        call_id="test_call",
        plan_revision="test_revision",
        message_sid=MESSAGE_SID,
    )


# ---------------------------------------
# Receipt validation tests
# ---------------------------------------


def test_valid_receipt(receipt):
    assert receipt.call_id == "test_call"
    assert receipt.plan_revision == "test_revision"
    assert receipt.message_sid == MESSAGE_SID
    assert receipt.created_at.tzinfo is not None


def test_missing_call_id():
    with pytest.raises(ValueError, match="Call ID"):
        SMSReceipt("", "test_revision", MESSAGE_SID)


def test_missing_plan_revision():
    with pytest.raises(ValueError, match="Plan revision"):
        SMSReceipt("test_call", "", MESSAGE_SID)


@pytest.mark.parametrize(
    "sid",
    [
        "",
        None,
        "invalid",
        "SM123",
        "SM" + "z" * 32,
        "AC" + "a" * 32,
    ],
)
def test_invalid_message_sid(sid):
    with pytest.raises(ValueError, match="Invalid Message SID"):
        SMSReceipt("test_call", "test_revision", sid)


def test_receipt_is_immutable(receipt):
    with pytest.raises(FrozenInstanceError):
        receipt.message_sid = OTHER_SID


# ---------------------------------------
# Storage and retrieval tests
# ---------------------------------------


def test_empty_store(store):
    assert store.count() == 0


def test_save_receipt(store, receipt):
    assert store.save(receipt) is True
    assert store.count() == 1


def test_lookup_by_call(store, receipt):
    store.save(receipt)

    assert store.get_by_call("test_call") == receipt


def test_lookup_by_sid(store, receipt):
    store.save(receipt)

    assert store.get_by_sid(MESSAGE_SID) == receipt


def test_unknown_call(store):
    assert store.get_by_call("unknown_call") is None


def test_unknown_sid(store):
    assert store.get_by_sid(MESSAGE_SID) is None


def test_multiple_receipts(store, receipt):
    second = SMSReceipt(
        "another_call",
        "another_revision",
        OTHER_SID,
    )

    assert store.save(receipt)
    assert store.save(second)

    assert store.count() == 2
    assert store.get_by_call("another_call") == second


# ---------------------------------------
# Duplicate and conflict tests
# ---------------------------------------


def test_duplicate_receipt(store, receipt):
    assert store.save(receipt)
    assert store.save(receipt)

    assert store.count() == 1


def test_equivalent_receipt(store, receipt):
    store.save(receipt)

    equivalent = SMSReceipt(
        receipt.call_id,
        receipt.plan_revision,
        receipt.message_sid,
    )

    assert store.save(equivalent)
    assert store.count() == 1
    assert store.get_by_call(receipt.call_id) == receipt


def test_same_call_different_sid(store, receipt):
    store.save(receipt)

    conflicting = SMSReceipt(
        receipt.call_id,
        receipt.plan_revision,
        OTHER_SID,
    )

    assert store.save(conflicting) is False
    assert store.count() == 1
    assert store.get_by_call(receipt.call_id) == receipt
    assert store.get_by_sid(OTHER_SID) is None


def test_same_call_different_revision(store, receipt):
    store.save(receipt)

    conflicting = SMSReceipt(
        receipt.call_id,
        "different_revision",
        MESSAGE_SID,
    )

    assert store.save(conflicting) is False
    assert store.count() == 1
    assert store.get_by_call(receipt.call_id) == receipt


def test_same_sid_different_call(store, receipt):
    store.save(receipt)

    conflicting = SMSReceipt(
        "different_call",
        receipt.plan_revision,
        MESSAGE_SID,
    )

    assert store.save(conflicting) is False
    assert store.count() == 1
    assert store.get_by_sid(MESSAGE_SID) == receipt
    assert store.get_by_call("different_call") is None


# ---------------------------------------
# Removal tests
# ---------------------------------------


def test_remove_receipt(store, receipt):
    store.save(receipt)

    assert store.remove(receipt.call_id) is True
    assert store.count() == 0
    assert store.get_by_call(receipt.call_id) is None
    assert store.get_by_sid(MESSAGE_SID) is None


def test_remove_unknown_receipt(store):
    assert store.remove("unknown_call") is False


def test_repeated_removal(store, receipt):
    store.save(receipt)

    assert store.remove(receipt.call_id) is True
    assert store.remove(receipt.call_id) is False


# ---------------------------------------
# Expiration tests
# ---------------------------------------


def test_prune_expired_receipts(store, receipt):
    expired = SMSReceipt(
        call_id="expired_call",
        plan_revision="old_revision",
        message_sid=OTHER_SID,
        created_at=(
            datetime.now(timezone.utc)
            - timedelta(hours=2)
        ),
    )

    store.save(receipt)
    store.save(expired)

    assert store.prune_expired(3600) == 1
    assert store.count() == 1

    assert store.get_by_call("expired_call") is None
    assert store.get_by_sid(OTHER_SID) is None

    assert store.get_by_call(receipt.call_id) == receipt


def test_prune_empty_store(store):
    assert store.prune_expired(3600) == 0


def test_prune_fresh_receipt(store, receipt):
    store.save(receipt)

    assert store.prune_expired(3600) == 0
    assert store.count() == 1


@pytest.mark.parametrize(
    "ttl",
    [0, -1, 1.5, True, None],
)
def test_invalid_ttl(store, ttl):
    with pytest.raises(ValueError, match="TTL"):
        store.prune_expired(ttl)
