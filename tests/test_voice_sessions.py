import asyncio
from datetime import UTC, datetime, timedelta

from app.sessions import ConnectionLimiter, SessionStore


def test_connection_limiter_is_non_blocking() -> None:
    async def scenario() -> None:
        limiter = ConnectionLimiter(1)
        assert await limiter.try_acquire() is True
        assert await limiter.try_acquire() is False
        await limiter.release()
        assert await limiter.try_acquire() is True

    asyncio.run(scenario())


def test_session_store_prunes_expired_calls() -> None:
    async def scenario() -> None:
        store = SessionStore(ttl_seconds=30)
        session = await store.create("CA-old", "en-US")
        session.updated_at = datetime.now(UTC) - timedelta(seconds=31)
        assert await store.prune_expired() == 1
        assert await store.get("CA-old") is None

    asyncio.run(scenario())
