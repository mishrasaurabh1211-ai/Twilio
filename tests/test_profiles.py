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

    get_resp = client.get(f"/api/profiles/{user_id}", headers={**HEADERS, "X-Profile-Owner": user_id})
    assert get_resp.status_code == 200

    upd_resp = client.put(
        f"/api/profiles/{user_id}",
        json={"areas_of_interest": ["agriculture"]},
        headers={**HEADERS, "X-Profile-Owner": user_id},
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
        headers={**HEADERS, "X-Profile-Owner": user_id},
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
        headers={**HEADERS, "X-Profile-Owner": user_id},
    )
    assert withdraw.status_code == 200
    assert withdraw.json()["consent"]["status"] == "withdrawn"
    assert withdraw.json()["preferences"]["sms_enabled"] is False

    upd_after = client.put(
        f"/api/profiles/{user_id}",
        json={"areas_of_interest": ["pension"]},
        headers={**HEADERS, "X-Profile-Owner": user_id},
    )
    assert upd_after.status_code == 403


def test_delete_profile(client: TestClient) -> None:
    create = client.post(
        "/api/profiles",
        json={"consent_given": True, "attributes": _valid_attr()},
        headers=HEADERS,
    )
    user_id = create.json()["user_id"]

    del_resp = client.delete(f"/api/profiles/{user_id}", headers={**HEADERS, "X-Profile-Owner": user_id})
    assert del_resp.status_code == 204

    get_after = client.get(f"/api/profiles/{user_id}", headers={**HEADERS, "X-Profile-Owner": user_id})
    assert get_after.status_code == 404


def test_unauthorized_access_rejected(client: TestClient) -> None:
    resp = client.get("/api/profiles/usr_doesnotexist")
    assert resp.status_code == 401


def test_unset_api_key_returns_503(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.profiles.router import create_profiles_router
    from app.profiles.service import ProfileService
    from app.profiles.store import ProfileStore

    monkeypatch.delenv("PROFILE_API_KEY", raising=False)
    store = ProfileStore(db_path=":memory:")
    svc = ProfileService(store=store)
    app = FastAPI()
    app.include_router(create_profiles_router(svc))
    client = TestClient(app)
    resp = client.get("/api/profiles/user-1")
    assert resp.status_code == 503


def test_persistent_sqlite_requires_encryption_key(tmp_path, monkeypatch):
    import pytest
    from cryptography.fernet import Fernet
    from app.profiles.store import ProfileStore

    db_file = str(tmp_path / "profiles.db")
    monkeypatch.delenv("PROFILE_ENCRYPTION_KEY", raising=False)
    with pytest.raises((ValueError, RuntimeError)):
        ProfileStore(db_path=db_file)

    key = Fernet.generate_key().decode("utf-8")
    store = ProfileStore(db_path=db_file, encryption_key=key)
    store.close()


def test_strict_bool_rejects_string_consent_and_get_after_withdrawal(monkeypatch):
    monkeypatch.setenv("PROFILE_API_KEY", "test-key")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.profiles.router import create_profiles_router
    from app.profiles.service import ProfileService
    from app.profiles.store import ProfileStore

    store = ProfileStore(db_path=":memory:")
    svc = ProfileService(store=store)
    app = FastAPI()
    app.include_router(create_profiles_router(svc))
    client = TestClient(app)
    headers = {"X-API-Key": "test-key"}

    bad = client.post(
        "/api/profiles",
        json={"user_id": "u-str", "consent_given": "yes", "attributes": {"state": "WB"}},
        headers=headers,
    )
    assert bad.status_code == 422

    created = client.post(
        "/api/profiles",
        json={"user_id": "u-wd", "consent_given": True, "attributes": {"state": "WB"}},
        headers=headers,
    )
    assert created.status_code in (200, 201)
    user_id = created.json()["user_id"]

    owner_headers = {**headers, "X-Profile-Owner": user_id}
    wd = client.post(
        f"/api/profiles/{user_id}/consent",
        json={"consent_given": False},
        headers=owner_headers,
    )
    assert wd.status_code == 200
    assert wd.json().get("attributes", {}) == {}

    after = client.get(f"/api/profiles/{user_id}", headers=owner_headers)
    assert after.status_code == 403


def test_cross_user_access_denied_by_owner_check(monkeypatch):
    monkeypatch.setenv("PROFILE_API_KEY", "test-key")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.profiles.router import create_profiles_router
    from app.profiles.service import ProfileService
    from app.profiles.store import ProfileStore

    store = ProfileStore(db_path=":memory:")
    svc = ProfileService(store=store)
    app = FastAPI()
    app.include_router(create_profiles_router(svc))
    client = TestClient(app)
    api_headers = {"X-API-Key": "test-key"}

    created = client.post(
        "/api/profiles",
        json={"consent_given": True, "attributes": {"state": "WB"}},
        headers=api_headers,
    )
    assert created.status_code == 201
    user_id = created.json()["user_id"]

    # Missing X-Profile-Owner -> 403
    assert client.get(f"/api/profiles/{user_id}", headers=api_headers).status_code == 403

    # Wrong X-Profile-Owner -> 403 on GET and PUT
    wrong_headers = {**api_headers, "X-Profile-Owner": "usr_someone_else"}
    assert client.get(f"/api/profiles/{user_id}", headers=wrong_headers).status_code == 403
    assert (
        client.put(
            f"/api/profiles/{user_id}",
            json={"attributes": {"state": "MH"}},
            headers=wrong_headers,
        ).status_code
        == 403
    )

    # Matching owner -> 200
    owner_headers = {**api_headers, "X-Profile-Owner": user_id}
    assert client.get(f"/api/profiles/{user_id}", headers=owner_headers).status_code == 200


def test_concurrent_update_cannot_override_consent_withdrawal():
    import threading
    from app.profiles.models import (
        ConsentStatus,
        ConsentUpdateRequest,
        ProfileCreateRequest,
        ProfileUpdateRequest,
    )
    from app.profiles.service import ConsentRequiredError, ProfileService
    from app.profiles.store import ProfileStore

    store = ProfileStore(db_path=":memory:")
    svc = ProfileService(store=store)
    profile = svc.create_profile(
        ProfileCreateRequest(consent_given=True, attributes={"state": "WB"})
    )

    errors = []

    def do_update():
        try:
            svc.update_profile(profile.user_id, ProfileUpdateRequest(attributes={"age": 25}))
        except ConsentRequiredError as exc:
            errors.append(exc)

    def do_withdraw():
        svc.update_consent(profile.user_id, ConsentUpdateRequest(consent_given=False))

    t1 = threading.Thread(target=do_withdraw)
    t2 = threading.Thread(target=do_update)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    raw = store.get(profile.user_id)
    assert raw is not None
    # Withdrawal always leaves the profile withdrawn with no stale attributes restored
    assert raw.consent.status == ConsentStatus.WITHDRAWN
    assert raw.attributes == {}


def test_separate_connection_consent_withdrawal_atomic(tmp_path):
    import threading
    from cryptography.fernet import Fernet
    from app.profiles.models import ConsentUpdateRequest, ProfileCreateRequest, ProfileUpdateRequest
    from app.profiles.service import ProfileService
    from app.profiles.store import ProfileStore

    db_file = str(tmp_path / "profiles.db")
    key = Fernet.generate_key().decode("utf-8")
    store_a = ProfileStore(db_path=db_file, encryption_key=key)
    store_b = ProfileStore(db_path=db_file, encryption_key=key)
    svc_a = ProfileService(store=store_a)
    svc_b = ProfileService(store=store_b)

    created = svc_a.create_profile(
        ProfileCreateRequest(consent_given=True, attributes={"state": "West Bengal"})
    )
    uid = created.user_id

    errors = []

    def withdraw():
        try:
            svc_b.update_consent(uid, ConsentUpdateRequest(consent_given=False))
        except Exception as exc:
            errors.append(exc)

    with store_a.transaction():
        t = threading.Thread(target=withdraw)
        t.start()
        t.join(timeout=0.3)
        svc_a.update_profile(uid, ProfileUpdateRequest(areas_of_interest=["health"]))

    t.join(timeout=5.0)
    assert not errors
    raw = store_b.get(uid)
    assert raw is not None
    status = raw.consent.status if hasattr(raw, "consent") else raw.consent_given
    assert getattr(status, "value", status) in ("withdrawn", False)
    assert raw.attributes == {}
