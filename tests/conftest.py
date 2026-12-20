import pytest

from app.config import Settings


@pytest.fixture
def voice_settings() -> Settings:
    return Settings(
        environment="test",
        public_base_url="https://voice.example.test",
        validate_signatures=False,
        max_concurrent_calls=2,
        session_ttl_seconds=60,
    )
