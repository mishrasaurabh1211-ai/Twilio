"""Environment-backed configuration for the voice transport."""

from __future__ import annotations

from dataclasses import dataclass
import os
from urllib.parse import urljoin, urlparse, urlunparse


DEFAULT_WELCOME_GREETING = (
    "Welcome to Haq Mera AI. This is an independent guidance service, "
    "not a government authority. How may I help you today?"
)


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings that never serialize secret values."""

    environment: str = "development"
    public_base_url: str = ""
    twilio_auth_token: str = ""
    validate_signatures: bool = True
    max_concurrent_calls: int = 5
    session_ttl_seconds: int = 900
    language: str = "en-US"
    tts_provider: str = "Google"
    transcription_provider: str = "Google"
    voice: str = "en-US-Chirp3-HD-Aoede"
    welcome_greeting: str = DEFAULT_WELCOME_GREETING

    @classmethod
    def from_env(cls) -> "Settings":
        """Create settings from environment variables."""

        return cls(
            environment=os.getenv("APP_ENV", "development").strip().lower(),
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/"),
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
            validate_signatures=_as_bool(
                os.getenv("TWILIO_VALIDATE_SIGNATURES"), True
            ),
            max_concurrent_calls=max(
                1, int(os.getenv("MAX_CONCURRENT_CALLS", "5"))
            ),
            session_ttl_seconds=max(
                30, int(os.getenv("SESSION_TTL_SECONDS", "900"))
            ),
            language=os.getenv("TWILIO_LANGUAGE", "en-US").strip(),
            tts_provider=os.getenv("TWILIO_TTS_PROVIDER", "Google").strip(),
            transcription_provider=os.getenv(
                "TWILIO_TRANSCRIPTION_PROVIDER", "Google"
            ).strip(),
            voice=os.getenv(
                "TWILIO_VOICE", "en-US-Chirp3-HD-Aoede"
            ).strip(),
            welcome_greeting=os.getenv(
                "TWILIO_WELCOME_GREETING", DEFAULT_WELCOME_GREETING
            ).strip(),
        )

    def http_url(self, path: str) -> str:
        """Return the externally visible HTTP URL for a route."""

        if not self.public_base_url:
            raise ValueError("PUBLIC_BASE_URL is not configured")
        return urljoin(f"{self.public_base_url}/", path.lstrip("/"))

    def websocket_url(self, path: str) -> str:
        """Return the externally visible WebSocket URL for a route."""

        parsed = urlparse(self.http_url(path))
        scheme = "wss" if parsed.scheme == "https" else "ws"
        return urlunparse(parsed._replace(scheme=scheme))

    def readiness_errors(self) -> list[str]:
        """List configuration blockers without revealing secret values."""

        errors: list[str] = []
        if self.environment == "production" and not self.public_base_url:
            errors.append("PUBLIC_BASE_URL is required in production")
        if self.public_base_url:
            parsed = urlparse(self.public_base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                errors.append("PUBLIC_BASE_URL must be an absolute HTTP(S) URL")
            if self.environment == "production" and parsed.scheme != "https":
                errors.append("PUBLIC_BASE_URL must use HTTPS in production")
        if self.validate_signatures and not self.twilio_auth_token:
            errors.append(
                "TWILIO_AUTH_TOKEN is required when signature validation is enabled"
            )
        return errors
