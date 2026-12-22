"""Cancellable ConversationRelay event loop."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

from app.config import Settings
from app.security import valid_websocket_request
from app.sessions import CallSession, ConnectionLimiter, SessionStore
from app.turns import TurnService
from app.voice.protocol import ProtocolError, completed_prompt, parse_event


LOGGER = logging.getLogger(__name__)


def _call_tag(call_sid: str) -> str:
    """Create a stable, non-reversible log tag instead of logging call IDs."""

    return hashlib.sha256(call_sid.encode("utf-8")).hexdigest()[:10]


async def _cancel(task: asyncio.Task[None] | None) -> None:
    if task is None or task.done():
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


class VoiceRelayHandler:
    """Own one WebSocket's lifecycle and transport-level cancellation."""

    def __init__(
        self,
        *,
        settings: Settings,
        store: SessionStore,
        limiter: ConnectionLimiter,
        turn_service: TurnService,
    ) -> None:
        self.settings = settings
        self.store = store
        self.limiter = limiter
        self.turn_service = turn_service

    async def handle(self, websocket: WebSocket) -> None:
        if not valid_websocket_request(websocket, self.settings):
            await websocket.close(code=1008, reason="Invalid Twilio signature")
            return
        if not await self.limiter.try_acquire():
            await websocket.close(code=1013, reason="Call capacity reached")
            return

        await websocket.accept()
        session: CallSession | None = None
        response_task: asyncio.Task[None] | None = None
        send_lock = asyncio.Lock()

        try:
            while True:
                event = parse_event(await websocket.receive_text())

                if event.type == "setup":
                    if session is not None:
                        raise ProtocolError("Setup event may only occur once")
                    call_sid = event.payload.get("callSid")
                    if not isinstance(call_sid, str) or not call_sid:
                        raise ProtocolError("Setup event requires callSid")
                    language = event.payload.get("lang", self.settings.language)
                    session = await self.store.create(
                        call_sid,
                        language if isinstance(language, str) else self.settings.language,
                    )
                    LOGGER.info("call_connected tag=%s", _call_tag(call_sid))
                    continue

                if session is None:
                    raise ProtocolError("Setup event must arrive before call events")

                prompt = completed_prompt(event)
                if prompt is not None:
                    utterance, language = prompt
                    await _cancel(response_task)
                    turn_id = await self.store.next_turn(session.call_sid)
                    if language:
                        session.language = language
                    response_task = asyncio.create_task(
                        self._respond(
                            websocket=websocket,
                            send_lock=send_lock,
                            session=session,
                            turn_id=turn_id,
                            utterance=utterance,
                        )
                    )
                elif event.type == "interrupt":
                    await self.store.next_turn(session.call_sid)
                    await _cancel(response_task)
                    response_task = None
                    LOGGER.info(
                        "call_interrupted tag=%s", _call_tag(session.call_sid)
                    )
                elif event.type == "error":
                    LOGGER.warning(
                        "relay_error tag=%s description=%s",
                        _call_tag(session.call_sid),
                        str(event.payload.get("description", "unknown"))[:200],
                    )
                elif event.type in {"info", "dtmf"}:
                    LOGGER.debug(
                        "relay_event tag=%s type=%s",
                        _call_tag(session.call_sid),
                        event.type,
                    )
                else:
                    LOGGER.debug(
                        "relay_event_ignored tag=%s type=%s",
                        _call_tag(session.call_sid),
                        event.type,
                    )

        except WebSocketDisconnect:
            pass
        except ProtocolError as error:
            LOGGER.warning("relay_protocol_error reason=%s", str(error))
            try:
                await websocket.close(code=1003, reason="Invalid relay event")
            except RuntimeError:
                pass
        finally:
            await _cancel(response_task)
            try:
                if session is not None:
                    LOGGER.info("call_disconnected tag=%s", _call_tag(session.call_sid))
                    drop_hook = getattr(self.turn_service, "drop_session", None)
                    try:
                        if callable(drop_hook):
                            result = drop_hook(session.call_sid)
                            if inspect.isawaitable(result):
                                await result
                    except Exception:
                        LOGGER.exception(
                            "drop_session_error tag=%s", _call_tag(session.call_sid)
                        )
                    finally:
                        await self.store.remove(session.call_sid)
            finally:
                await self.limiter.release()

    async def _respond(
        self,
        *,
        websocket: WebSocket,
        send_lock: asyncio.Lock,
        session: CallSession,
        turn_id: int,
        utterance: str,
    ) -> None:
        try:
            async for token in self.turn_service.stream_reply(session, utterance):
                if not await self.store.is_current(session.call_sid, turn_id):
                    return
                if not token:
                    continue
                async with send_lock:
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "text",
                                "token": token,
                                "last": False,
                                "lang": session.language,
                                "interruptible": True,
                            }
                        )
                    )
            if not await self.store.is_current(session.call_sid, turn_id):
                return
            async with send_lock:
                await websocket.send_text(
                    json.dumps({"type": "text", "token": "", "last": True})
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception(
                "turn_service_error tag=%s turn=%s",
                _call_tag(session.call_sid),
                turn_id,
            )
            if not await self.store.is_current(session.call_sid, turn_id):
                return
            async with send_lock:
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "text",
                            "token": (
                                "I am sorry, the guidance service is temporarily "
                                "unavailable. Please try again shortly."
                            ),
                            "last": True,
                            "lang": session.language,
                            "interruptible": True,
                        }
                    )
                )
