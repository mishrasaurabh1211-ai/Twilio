"""Bounded in-memory call sessions for the hackathon MVP."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


@dataclass(slots=True)
class CallSession:
    """Minimal non-PII state owned by the transport layer."""

    call_sid: str
    language: str
    turn_id: int = 0
    agent_state: Any = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class SessionStore:
    """Concurrency-safe single-worker session store."""

    def __init__(self, ttl_seconds: int) -> None:
        self._ttl = timedelta(seconds=ttl_seconds)
        self._sessions: dict[str, CallSession] = {}
        self._lock = asyncio.Lock()

    async def create(self, call_sid: str, language: str) -> CallSession:
        async with self._lock:
            session = CallSession(call_sid=call_sid, language=language)
            self._sessions[call_sid] = session
            return session

    async def get(self, call_sid: str) -> CallSession | None:
        async with self._lock:
            return self._sessions.get(call_sid)

    async def next_turn(self, call_sid: str) -> int:
        async with self._lock:
            session = self._sessions[call_sid]
            session.turn_id += 1
            session.updated_at = datetime.now(UTC)
            return session.turn_id

    async def is_current(self, call_sid: str, turn_id: int) -> bool:
        async with self._lock:
            session = self._sessions.get(call_sid)
            return session is not None and session.turn_id == turn_id

    async def remove(self, call_sid: str) -> None:
        async with self._lock:
            self._sessions.pop(call_sid, None)

    async def prune_expired(self) -> int:
        cutoff = datetime.now(UTC) - self._ttl
        async with self._lock:
            expired = [
                call_sid
                for call_sid, session in self._sessions.items()
                if session.updated_at < cutoff
            ]
            for call_sid in expired:
                del self._sessions[call_sid]
            return len(expired)

    async def count(self) -> int:
        async with self._lock:
            return len(self._sessions)


class ConnectionLimiter:
    """Small non-blocking admission control for live WebSockets."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._active = 0
        self._lock = asyncio.Lock()

    async def try_acquire(self) -> bool:
        async with self._lock:
            if self._active >= self._limit:
                return False
            self._active += 1
            return True

    async def release(self) -> None:
        async with self._lock:
            self._active = max(0, self._active - 1)
