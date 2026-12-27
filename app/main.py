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

LOGGER = logging.getLogger(__name__)


def _build_default_turn_service() -> tuple[TurnService, str]:
    """Select M2TurnService when USE_M2_AGENT=true, otherwise fall back to EchoTurnService."""
    use_m2 = os.getenv("USE_M2_AGENT", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if not use_m2:
        return EchoTurnService(), "echo"

    try:
        from app.agent.controller import DialogueController  # noqa: PLC0415
        from app.agent.provider import MockLLMProvider  # noqa: PLC0415
        from app.agent.tools import AgentToolkit  # noqa: PLC0415
        from app.agent.turn_adapter import M2TurnService  # noqa: PLC0415
        from app.knowledge.loader import load_registry  # noqa: PLC0415

        registry = load_registry(allow_test_only=False)
        toolkit = AgentToolkit(registry, allow_test_only=False)
        controller = DialogueController(
            toolkit=toolkit,
            provider=MockLLMProvider(),
        )
        return M2TurnService(controller=controller), "agent"
    except Exception:
        LOGGER.exception(
            "Failed to initialize M2TurnService; falling back to EchoTurnService"
        )
        return EchoTurnService(), "echo"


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

    if turn_service is not None:
        active_turn_service: TurnService = turn_service
        mode = "echo" if isinstance(turn_service, EchoTurnService) else "agent"
    else:
        active_turn_service, mode = _build_default_turn_service()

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
        turn_service=active_turn_service,
    )
    active_profile_service = profile_service
    if active_profile_service is None and os.getenv("PROFILE_API_KEY") and os.getenv("PROFILE_ENCRYPTION_KEY"):
        active_profile_service = ProfileService()

    app.state.settings = active_settings
    app.state.session_store = store
    app.state.relay = relay
    app.state.mode = mode
    app.state.profile_service = active_profile_service

    if active_profile_service is not None:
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
                "mode": mode,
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
