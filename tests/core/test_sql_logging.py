import asyncio

from fastapi import FastAPI
from sqlalchemy import text
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from app.core.db import engine
from app.core.dependencies import AsyncDb
from app.core.security import setup_security_middleware
from tests.core.test_security import _get


async def test_concurrent_requests_have_separate_sql_counts():
    app = FastAPI()

    @app.get("/queries/{count}")
    async def queries(count: int, db: AsyncDb) -> None:
        for _ in range(count):
            await db.execute(text("SELECT 1"))

    secured = setup_security_middleware(app)
    try:
        with capture_logs(processors=[merge_contextvars]) as logs:
            await asyncio.gather(
                _get(secured, "/queries/1", **{"X-Request-ID": "first"}),
                _get(secured, "/queries/3", **{"X-Request-ID": "second"}),
            )
    finally:
        await engine.dispose()
    assert {entry["request_id"]: entry["db_queries"] for entry in logs} == {"first": 1, "second": 3}
    assert all(entry["db_ms"] >= entry["db_slowest_query_ms"] > 0 for entry in logs)
    assert all(entry["db_pool_wait_ms"] > 0 for entry in logs)
