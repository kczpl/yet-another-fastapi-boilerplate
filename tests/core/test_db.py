from contextlib import nullcontext

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core import db
from app.core.db import AppSession, connect_args, engine, on_commit, session_scope, to_psycopg_url
from app.core.stats import QueryStats
from tests.factories.probe import Probe, ProbeFactory


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql://app:app@db/app", "postgresql+psycopg://app:app@db/app"),
        ("postgresql+asyncpg://app:app@db/app", "postgresql+psycopg://app:app@db/app"),
        ("postgresql+psycopg://app:app@db/app", "postgresql+psycopg://app:app@db/app"),
    ],
)
def test_to_psycopg_url(url: str, expected: str):
    assert to_psycopg_url(url) == expected


async def test_app_engine_ends_idle_transactions():
    # The suite uses its own engine; this checks the timeout on the application engine.
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(text("SHOW application_name")) == "api"
            assert await connection.scalar(text("SHOW idle_in_transaction_session_timeout")) == "1min"
            assert await connection.scalar(text("SHOW statement_timeout")) == "15s"
            assert await connection.scalar(text("SHOW lock_timeout")) == "2s"
    finally:
        # No pooled connection may outlive the test event loop.
        await engine.dispose()


def test_zero_idle_timeout_sends_no_startup_option():
    # PgBouncer rejects an unknown startup option, so 0 must remove it.
    assert connect_args("api") == {"application_name": "api", "connect_timeout": 5}


@pytest.fixture
async def scoped_sessions(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    # session_scope() opens its sessions on the test connection. Its commit releases a savepoint,
    # and the test teardown rolls back the outer transaction and the temporary table.
    await db_session.execute(text("CREATE TEMPORARY TABLE scope_probe (name text NOT NULL)"))
    sessions = async_sessionmaker(
        db_session.bind, class_=AppSession, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    monkeypatch.setattr(db, "SessionLocal", sessions)


async def _probe_names(session: AsyncSession) -> list[str]:
    return list((await session.scalars(text("SELECT name FROM scope_probe ORDER BY name"))).all())


@pytest.mark.usefixtures("scoped_sessions")
async def test_session_scope_commits_on_success(db_session: AsyncSession):
    async with session_scope() as session:
        await session.execute(text("INSERT INTO scope_probe (name) VALUES ('kept')"))

    assert await _probe_names(db_session) == ["kept"]


@pytest.mark.usefixtures("scoped_sessions")
async def test_session_scope_rolls_back_on_error(db_session: AsyncSession):
    async def fail_after_insert() -> None:
        async with session_scope() as session:
            await session.execute(text("INSERT INTO scope_probe (name) VALUES ('discarded')"))
            raise RuntimeError("task failed")

    async with session_scope() as session:
        await session.execute(text("INSERT INTO scope_probe (name) VALUES ('kept')"))
    with pytest.raises(RuntimeError, match="task failed"):
        await fail_after_insert()

    assert await _probe_names(db_session) == ["kept"]


@pytest.mark.usefixtures("scoped_sessions")
@pytest.mark.parametrize("fail", [False, True], ids=["task_succeeds", "task_fails"])
async def test_session_scope_runs_the_callbacks_of_a_worker_service_after_its_commit(
    db_session: AsyncSession, fail: bool
):
    # A worker service does not commit. The commit of session_scope() runs its callbacks.
    seen: list[list[str]] = []

    async def read_committed() -> None:
        seen.append(await _probe_names(db_session))

    with pytest.raises(RuntimeError) if fail else nullcontext():
        async with session_scope() as session:
            await session.execute(text("INSERT INTO scope_probe (name) VALUES ('kept')"))
            on_commit(session, read_committed)
            assert seen == []
            if fail:
                raise RuntimeError("task failed")

    assert seen == ([] if fail else [["kept"]])


async def test_app_sessions_run_on_commit_callbacks():
    # Routes and workers get their sessions from SessionLocal. A plain AsyncSession refuses on_commit().
    seen: list[str] = []

    async def record() -> None:
        seen.append("committed")

    try:
        async with db.SessionLocal() as session:
            await session.execute(text("SELECT 1"))
            on_commit(session, record)
            await session.commit()
    finally:
        # No pooled connection may outlive the test event loop.
        await engine.dispose()

    assert seen == ["committed"]


class _Recorder:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.calls: list[tuple[str, bool]] = []

    async def __call__(self, name: str) -> None:
        self.calls.append((name, self.db.in_transaction()))


@pytest.mark.usefixtures("probe_table")
async def test_on_commit_runs_callbacks_once_in_order_after_the_commit(db_session: AsyncSession):
    record = _Recorder(db_session)
    await ProbeFactory.create()

    on_commit(db_session, record, "first")
    on_commit(db_session, record, name="second")
    assert record.calls == []
    await db_session.commit()
    await db_session.commit()

    assert record.calls == [("first", False), ("second", False)]


@pytest.mark.parametrize("end", ["rollback", "close", "reset"])
@pytest.mark.usefixtures("probe_table")
async def test_on_commit_callback_of_an_ended_transaction_never_runs(db_session: AsyncSession, end: str):
    record = _Recorder(db_session)
    await ProbeFactory.create()
    on_commit(db_session, record, "dropped")

    await getattr(db_session, end)()
    await ProbeFactory.create()
    on_commit(db_session, record, "next")
    await db_session.commit()

    assert record.calls == [("next", False)]


@pytest.mark.usefixtures("probe_table")
async def test_on_commit_callback_of_a_failed_commit_never_runs(db_session: AsyncSession):
    record = _Recorder(db_session)
    db_session.add(Probe(name=""))
    on_commit(db_session, record, "lost")

    with pytest.raises(IntegrityError, match="probe_name"):
        await db_session.commit()
    await db_session.rollback()
    await ProbeFactory.create()
    on_commit(db_session, record, "next")
    await db_session.commit()

    assert record.calls == [("next", False)]


@pytest.mark.usefixtures("probe_table")
async def test_on_commit_failed_callback_keeps_the_commit_and_skips_the_rest(db_session: AsyncSession):
    record = _Recorder(db_session)
    row = await ProbeFactory.create()

    async def fail() -> None:
        raise RuntimeError("broker unavailable")

    on_commit(db_session, fail)
    on_commit(db_session, record, "skipped")
    with pytest.raises(RuntimeError, match="broker unavailable"):
        await db_session.commit()
    await db_session.rollback()

    assert record.calls == []
    assert await db_session.scalar(select(Probe.id).where(Probe.id == row.id)) == row.id


@pytest.mark.usefixtures("probe_table")
async def test_on_commit_in_a_savepoint_is_refused(db_session: AsyncSession):
    record = _Recorder(db_session)
    await ProbeFactory.create()
    async with db_session.begin_nested():
        with pytest.raises(RuntimeError, match="outside begin"):
            on_commit(db_session, record, "refused")
    await db_session.commit()

    assert record.calls == []


async def test_on_commit_in_a_begin_block_is_refused(db_session: AsyncSession):
    # The end of the block commits without AppSession.commit(), so the callback would never run.
    record = _Recorder(db_session)
    async with db_session.begin():
        with pytest.raises(RuntimeError, match="outside begin"):
            on_commit(db_session, record, "refused")
    await db_session.commit()

    assert record.calls == []


@pytest.mark.usefixtures("probe_table")
async def test_on_commit_without_an_open_transaction_is_refused(db_session: AsyncSession):
    # No commit follows, for example after the commit of the use case. The callback would be lost.
    record = _Recorder(db_session)
    await ProbeFactory.create()
    await db_session.commit()

    with pytest.raises(RuntimeError, match="needs an open transaction"):
        on_commit(db_session, record, "refused")
    await db_session.commit()

    assert record.calls == []


async def test_on_commit_without_the_app_session_is_refused(engine: AsyncEngine):
    async with AsyncSession(engine) as plain:
        record = _Recorder(plain)
        with pytest.raises(TypeError, match="needs an AppSession"):
            on_commit(plain, record, "refused")
        await plain.commit()

    assert record.calls == []


async def test_failed_sql_is_included_in_request_timings():
    stats = QueryStats()
    try:
        async with engine.connect() as connection, connection.begin():
            with db.query_stats.set(stats), pytest.raises(DBAPIError):
                await connection.execute(text("SELECT 1 / 0"))
            await connection.rollback()
        assert stats.count == 1
        assert stats.seconds == stats.slowest > 0
    finally:
        await engine.dispose()
