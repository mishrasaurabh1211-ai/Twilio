"""FastAPI entry point for the M1 voice platform."""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response

from app.config import Settings
from app.profiles import ProfileService, create_profiles_router
from app.security import valid_http_request
from app.sessions import ConnectionLimiter, SessionStore
from app.turns import EchoTurnService, TurnService
from app.voice.handler import VoiceRelayHandler
from app.voice.twiml import build_inbound_twiml


def create_app(
    *,
    settings: Settings | None = None,
    turn_service: TurnService | None = None,
    profile_service: ProfileService | None = None,
) -> FastAPI:
    """Create an injectable application for tests and M2 integration."""

    load_dotenv()
    active_settings = settings or Settings.from_env()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    app = FastAPI(
        title="Haq Mera AI Voice Transport",
        version="0.1.0",
        docs_url=None if active_settings.environment == "production" else "/docs",
        redoc_url=None,
    )
    store = SessionStore(active_settings.session_ttl_seconds)
    limiter = ConnectionLimiter(active_settings.max_concurrent_calls)
    relay = VoiceRelayHandler(
        settings=active_settings,
        store=store,
        limiter=limiter,
        turn_service=turn_service or EchoTurnService(),
    )
    active_profile_service = profile_service or ProfileService()
    app.state.settings = active_settings
    app.state.session_store = store
    app.state.relay = relay
    app.state.profile_service = active_profile_service

    app.include_router(create_profiles_router(service=active_profile_service))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> JSONResponse:
        errors = active_settings.readiness_errors()
        status_code = 503 if errors else 200
        return JSONResponse(
            status_code=status_code,
            content={
                "status": "not_ready" if errors else "ready",
                "mode": "echo" if turn_service is None else "agent",
                "signature_validation": active_settings.validate_signatures,
                "active_sessions": await store.count(),
                "errors": errors,
            },
        )

    @app.post("/voice/inbound")
    async def inbound(request: Request) -> Response:
        if not await valid_http_request(request, active_settings):
            raise HTTPException(status_code=403, detail="Invalid Twilio signature")
        try:
            twiml = build_inbound_twiml(active_settings)
        except ValueError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return Response(content=twiml, media_type="text/xml")

    @app.websocket("/voice/relay")
    async def voice_relay(websocket: WebSocket) -> None:
        await relay.handle(websocket)

    return app


app = create_app()
