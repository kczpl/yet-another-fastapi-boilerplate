import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from structlog.testing import capture_logs

from app.core.db import on_commit
from app.core.transactions import retry_transaction


@pytest.fixture
async def stock(engine: AsyncEngine):
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE tx_stock (id int PRIMARY KEY, qty int NOT NULL CHECK(qty >= 0))"))
        await conn.execute(text("INSERT INTO tx_stock VALUES (1,1), (2,1)"))
    try:
        yield
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE tx_stock"))


@pytest.mark.usefixtures("stock")
@pytest.mark.parametrize(
    ("serializable", "state", "expected"), [(False, "40P01", 2), (True, "40001", 1)], ids=["deadlock", "write_skew"]
)
async def test_conflict_replays_the_whole_transaction(
    engine: AsyncEngine, serializable: bool, state: str, expected: int
):
    ready = asyncio.Barrier(2)
    sessions = []

    async def run(first: int):
        async def change(db: AsyncSession):
            sessions.append(db)
            total = await db.scalar(text("SELECT sum(qty) FROM tx_stock"))
            if serializable and total <= 1:
                return False
            if not serializable:
                await db.execute(text("UPDATE tx_stock SET qty = qty+1 WHERE id=:id"), {"id": first})
            # Only the two original attempts meet. A retry must read the committed state.
            if len(sessions) <= 2:
                await ready.wait()
            await db.execute(text("UPDATE tx_stock SET qty = qty-1 WHERE id=:id"), {"id": 3 - first})
            return True

        return await retry_transaction(change, bind=engine, serializable=serializable)

    with capture_logs() as logs:
        async with asyncio.timeout(10):
            results = await asyncio.gather(run(1), run(2))
    assert len(set(sessions)) == 3
    assert sum(results) == expected
    retries = [entry for entry in logs if entry["event"] == "db_transaction_retry"]
    assert [entry["sqlstate"] for entry in retries] == [state]
    assert retries[0]["attempt"] == 1
    assert 0 < retries[0]["retry_delay_ms"] <= 50
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT sum(qty) FROM tx_stock")) == expected


@pytest.mark.usefixtures("stock")
async def test_permanent_error_rolls_back_both_writes_once(engine: AsyncEngine):
    calls = 0

    async def change(db: AsyncSession):
        nonlocal calls
        calls += 1
        await db.execute(text("UPDATE tx_stock SET qty=2 WHERE id=1"))
        await db.execute(text("UPDATE tx_stock SET qty=-1 WHERE id=2"))

    with pytest.raises(IntegrityError, match="tx_stock_qty_check"):
        await retry_transaction(change, bind=engine)
    assert calls == 1
    async with engine.connect() as conn:
        assert (await conn.scalars(text("SELECT qty FROM tx_stock ORDER BY id"))).all() == [1, 1]


@pytest.mark.parametrize(("state", "attempts"), [("40001", 3), ("08007", 1), ("57014", 1)])
async def test_retry_limit_and_uncertain_outcomes(engine: AsyncEngine, state: str, attempts: int):
    calls = 0

    async def fail(db: AsyncSession):
        nonlocal calls
        calls += 1
        await db.execute(text("SELECT set_config('probe.sqlstate', :state, true)"), {"state": state})
        await db.execute(text("DO $$ BEGIN RAISE EXCEPTION USING ERRCODE = current_setting('probe.sqlstate'); END $$"))

    with pytest.raises(DBAPIError) as error:
        await retry_transaction(fail, bind=engine)
    assert getattr(error.value.orig, "sqlstate", None) == state
    assert calls == attempts


@pytest.mark.parametrize("action", ["commit", "rollback", "on_commit"])
async def test_operation_cannot_finish_the_attempt_or_register_a_callback(engine: AsyncEngine, action: str):
    async def bad(db: AsyncSession):
        if action == "on_commit":
            on_commit(db, asyncio.sleep, 0)
        else:
            await getattr(db, action)()

    with pytest.raises(RuntimeError, match=r"retry_transaction|outside begin"):
        await retry_transaction(bad, bind=engine)
