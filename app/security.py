"""Twilio request-signature validation helpers."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urljoin, urlparse, urlunparse

from fastapi import Request, WebSocket
from twilio.request_validator import RequestValidator

from app.config import Settings


def _public_url(
    *, path: str, query: str, fallback_url: str, settings: Settings, websocket: bool
) -> str:
    if settings.public_base_url:
        result = urljoin(f"{settings.public_base_url}/", path.lstrip("/"))
        parsed = urlparse(result)
        if websocket:
            parsed = parsed._replace(
                scheme="wss" if parsed.scheme == "https" else "ws"
            )
        if query:
            parsed = parsed._replace(query=query)
        return urlunparse(parsed)
    return fallback_url


def _valid(
    *, url: str, params: Mapping[str, str], signature: str, settings: Settings
) -> bool:
    if not settings.validate_signatures:
        return True
    if not signature or not settings.twilio_auth_token:
        return False
    validator = RequestValidator(settings.twilio_auth_token)
    return bool(validator.validate(url, dict(params), signature))


async def valid_http_request(request: Request, settings: Settings) -> bool:
    """Validate a Twilio form webhook against its public URL."""

    form = await request.form()
    params = {key: str(value) for key, value in form.multi_items()}
    url = _public_url(
        path=request.url.path,
        query=request.url.query,
        fallback_url=str(request.url),
        settings=settings,
        websocket=False,
    )
    return _valid(
        url=url,
        params=params,
        signature=request.headers.get("X-Twilio-Signature", ""),
        settings=settings,
    )


def valid_websocket_request(websocket: WebSocket, settings: Settings) -> bool:
    """Validate the initial ConversationRelay WebSocket handshake."""

    url = _public_url(
        path=websocket.url.path,
        query=websocket.url.query,
        fallback_url=str(websocket.url),
        settings=settings,
        websocket=True,
    )
    return _valid(
        url=url,
        params={},
        signature=websocket.headers.get("X-Twilio-Signature", ""),
        settings=settings,
    )
