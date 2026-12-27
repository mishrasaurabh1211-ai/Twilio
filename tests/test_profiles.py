from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.contracts import ALLOWED_FIELDS
from app.profiles import ProfileService, ProfileStore, create_profiles_router


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PROFILE_API_KEY", "test-secret-key")
    store = ProfileStore(db_path=":memory:")
    service = ProfileService(store=store)
    app = FastAPI()
    app.include_router(create_profiles_router(service=service))
    return TestClient(app)


HEADERS = {"X-API-Key": "test-secret-key"}


def _valid_attr() -> dict:
    # Pick a guaranteed allowed field from M3's ALLOWED_FIELDS
    field = "age" if "age" in ALLOWED_FIELDS else sorted(ALLOWED_FIELDS)[0]
    return {field: 25 if field == "age" else "test"}


def test_create_profile_with_consent(client: TestClient) -> None:
    resp = client.post(
        "/api/profiles",
        json={
            "consent_given": True,
            "attributes": _valid_attr(),
            "areas_of_interest": ["health", "education"],
            "preferences": {
                "sms_enabled": True,
                "scheme_updates": True,
                "deadline_reminders": False,
                "preferred_language": "bn",
            },
        },
        headers=HEADERS,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["user_id"].startswith("usr_")
    assert data["consent"]["status"] == "granted"
    assert data["preferences"]["preferred_language"] == "bn"


def test_create_profile_without_consent_blocked(client: TestClient) -> None:
    resp = client.post(
        "/api/profiles",
        json={"consent_given": False, "attributes": _valid_attr()},
        headers=HEADERS,
    )
    assert resp.status_code == 403


def test_data_minimisation_rejects_disallowed_fields(client: TestClient) -> None:
    resp = client.post(
        "/api/profiles",
        json={
            "consent_given": True,
            "attributes": {"phone_number": "9999999999"},
        },
        headers=HEADERS,
    )
    assert resp.status_code == 422


def test_get_update_and_preferences_lifecycle(client: TestClient) -> None:
    create = client.post(
        "/api/profiles",
        json={"consent_given": True, "attributes": _valid_attr()},
        headers=HEADERS,
    )
    user_id = create.json()["user_id"]

    get_resp = client.get(f"/api/profiles/{user_id}", headers=HEADERS)
    assert get_resp.status_code == 200

    upd_resp = client.put(
        f"/api/profiles/{user_id}",
        json={"areas_of_interest": ["agriculture"]},
        headers=HEADERS,
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["areas_of_interest"] == ["agriculture"]

    pref_resp = client.patch(
        f"/api/profiles/{user_id}/preferences",
        json={
            "sms_enabled": True,
            "scheme_updates": True,
            "deadline_reminders": True,
            "preferred_language": "hi",
        },
        headers=HEADERS,
    )
    assert pref_resp.status_code == 200
    assert pref_resp.json()["preferences"]["sms_enabled"] is True


def test_consent_withdrawal_disables_sms_and_blocks_updates(client: TestClient) -> None:
    create = client.post(
        "/api/profiles",
        json={
            "consent_given": True,
            "attributes": _valid_attr(),
            "preferences": {"sms_enabled": True, "scheme_updates": True, "preferred_language": "en"},
        },
        headers=HEADERS,
    )
    user_id = create.json()["user_id"]

    withdraw = client.post(
        f"/api/profiles/{user_id}/consent",
        json={"consent_given": False},
        headers=HEADERS,
    )
    assert withdraw.status_code == 200
    assert withdraw.json()["consent"]["status"] == "withdrawn"
    assert withdraw.json()["preferences"]["sms_enabled"] is False

    upd_after = client.put(
        f"/api/profiles/{user_id}",
        json={"areas_of_interest": ["pension"]},
        headers=HEADERS,
    )
    assert upd_after.status_code == 403


def test_delete_profile(client: TestClient) -> None:
    create = client.post(
        "/api/profiles",
        json={"consent_given": True, "attributes": _valid_attr()},
        headers=HEADERS,
    )
    user_id = create.json()["user_id"]

    del_resp = client.delete(f"/api/profiles/{user_id}", headers=HEADERS)
    assert del_resp.status_code == 204

    get_after = client.get(f"/api/profiles/{user_id}", headers=HEADERS)
    assert get_after.status_code == 404


def test_unauthorized_access_rejected(client: TestClient) -> None:
    resp = client.get("/api/profiles/usr_doesnotexist")
    assert resp.status_code == 401
