from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import Settings
from app.main import create_app


def test_health_and_ready(voice_settings: Settings) -> None:
    with TestClient(create_app(settings=voice_settings)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
        assert ready.json()["mode"] == "echo"


def test_inbound_twiml_points_to_public_wss(voice_settings: Settings) -> None:
    with TestClient(create_app(settings=voice_settings)) as client:
        response = client.post("/voice/inbound")
    assert response.status_code == 200
    assert 'url="wss://voice.example.test/voice/relay"' in response.text
    assert "ConversationRelay" in response.text
    assert "independent guidance service" in response.text


def test_http_signature_is_required() -> None:
    secure = Settings(
        environment="test",
        public_base_url="https://voice.example.test",
        twilio_auth_token="test-token",
        validate_signatures=True,
    )
    with TestClient(create_app(settings=secure)) as client:
        assert client.post("/voice/inbound").status_code == 403
        signature = RequestValidator("test-token").compute_signature(
            "https://voice.example.test/voice/inbound", {}
        )
        accepted = client.post(
            "/voice/inbound", headers={"X-Twilio-Signature": signature}
        )
    assert accepted.status_code == 200


def test_production_readiness_requires_https_and_token() -> None:
    production = Settings(
        environment="production",
        public_base_url="http://voice.example.test",
        validate_signatures=True,
    )
    with TestClient(create_app(settings=production)) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert "PUBLIC_BASE_URL must use HTTPS in production" in response.json()["errors"]
    assert any("TWILIO_AUTH_TOKEN" in item for item in response.json()["errors"])
