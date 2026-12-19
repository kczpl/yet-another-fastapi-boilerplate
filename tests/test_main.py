import asyncio
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool
from structlog.testing import capture_logs

from app.core.config import database_config
from app.core.db import engine, get_db
from app.core.dependencies import api_config
from app.main import api, app


async def test_ready_answers_ok_when_the_database_answers(client: AsyncClient):
    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.text == "OK"


async def test_ready_answers_503_without_the_database():
    # No server listens on port 1, so the connection fails at once.
    unreachable = create_async_engine("postgresql+psycopg://app:app@127.0.0.1:1/app")

    async def unreachable_db() -> AsyncGenerator[AsyncSession]:
        async with AsyncSession(unreachable) as session:
            yield session

    api.dependency_overrides[get_db] = unreachable_db
    try:
        with capture_logs() as logs:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.get("/ready")
    finally:
        api.dependency_overrides.clear()
        await unreachable.dispose()

    assert response.status_code == 503
    assert [entry["event"] for entry in logs] == ["readiness_check_failed"]


async def test_readiness_times_out_while_the_pool_is_busy(monkeypatch):
    monkeypatch.setattr(api_config, "READY_TIMEOUT", 0.05)
    try:
        async with AsyncExitStack() as stack:
            for _ in range(database_config.POOL_SIZE + database_config.POOL_MAX_OVERFLOW):
                await stack.enter_async_context(engine.connect())
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                async with asyncio.timeout(2):
                    response = await client.get("/ready")
                    assert response.status_code == 503
                    assert (await client.get("/up")).status_code == 200
    finally:
        await engine.dispose()


async def test_database_returns_to_pool_before_body_send():
    snapshots = []

    async def observe(scope, receive, send):
        async def sample(message):
            if message["type"] == "http.response.body":
                assert isinstance(engine.pool, AsyncAdaptedQueuePool)
                snapshots.append(engine.pool.checkedout())
            await send(message)

        await app(scope, receive, sample)

    try:
        async with AsyncClient(transport=ASGITransport(app=observe), base_url="http://test") as client:
            assert (await client.get("/ready")).status_code == 200
        assert snapshots == [0]
    finally:
        await engine.dispose()
