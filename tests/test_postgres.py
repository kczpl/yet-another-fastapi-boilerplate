import asyncio
from contextlib import AsyncExitStack

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.pool import AsyncAdaptedQueuePool
from structlog.testing import capture_logs

from app.core.db import engine
from app.core.dependencies import api_config
from app.core.extras import database_config
from app.main import app


async def test_ready_answers_ok_when_the_database_answers(client: AsyncClient):
    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.text == "OK"


@pytest_asyncio.fixture
async def probe_client():
    # The standard client replaces get_db. These probes must use the application pool.
    await engine.dispose()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client
    finally:
        await engine.dispose()


async def test_readiness_recovers_when_postgres_returns(probe_client: AsyncClient, unused_tcp_port: int):
    def offline(dialect, _record, args, params):
        return dialect.connect(*args, **(params | {"host": "127.0.0.1", "port": unused_tcp_port}))

    event.listen(engine.sync_engine, "do_connect", offline)
    try:
        with capture_logs() as logs:
            assert (await probe_client.get("/ready")).status_code == 503
            assert (await probe_client.get("/up")).status_code == 200
        assert [entry["event"] for entry in logs] == ["readiness_check_failed"]
    finally:
        event.remove(engine.sync_engine, "do_connect", offline)

    assert (await probe_client.get("/ready")).status_code == 200


async def test_readiness_recovers_after_pool_exhaustion(probe_client: AsyncClient, monkeypatch):
    async with AsyncExitStack() as stack:
        for _ in range(database_config.POOL_SIZE + database_config.POOL_MAX_OVERFLOW):
            await stack.enter_async_context(engine.connect())
        with monkeypatch.context() as busy:
            busy.setattr(api_config, "READY_TIMEOUT", 0.05)
            async with asyncio.timeout(2):
                assert (await probe_client.get("/ready")).status_code == 503
                assert (await probe_client.get("/up")).status_code == 200

    assert (await probe_client.get("/ready")).status_code == 200
    assert isinstance(engine.pool, AsyncAdaptedQueuePool)
    assert engine.pool.checkedout() == 0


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
