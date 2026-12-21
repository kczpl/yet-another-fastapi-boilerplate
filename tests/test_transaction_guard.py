import pytest

pytest.importorskip("celery")

from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from unittest.mock import MagicMock

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db import session_scope
from app.workers import publisher
from app.workers.registry import heartbeat_default_task
from tests.factories.probe import Probe, ProbeFactory


async def pending_add(db: AsyncSession, row: Probe) -> None:
    db.add(Probe(name="Queued"))


async def pending_change(db: AsyncSession, row: Probe) -> None:
    row.name = "Changed"


async def pending_delete(db: AsyncSession, row: Probe) -> None:
    await db.delete(row)


async def flushed_add(db: AsyncSession, row: Probe) -> None:
    db.add(Probe(name="Queued"))
    await db.flush()


async def orm_update(db: AsyncSession, row: Probe) -> None:
    await db.execute(update(Probe).values(name="Changed"))


async def raw_update(db: AsyncSession, row: Probe) -> None:
    await db.execute(text("UPDATE transaction_probe SET name = 'Changed'"))


async def raw_merge(db: AsyncSession, row: Probe) -> None:
    await db.execute(
        text(
            "MERGE INTO transaction_probe USING (SELECT 1) AS source ON true "
            "WHEN MATCHED THEN UPDATE SET name = 'Changed'"
        )
    )


async def committed_add(db: AsyncSession, row: Probe) -> None:
    await flushed_add(db, row)
    await db.commit()


async def discarded_add(db: AsyncSession, row: Probe) -> None:
    await flushed_add(db, row)
    await db.rollback()


async def row_lock(db: AsyncSession, row: Probe) -> None:
    await db.execute(select(Probe).with_for_update())
    await db.execute(text("SELECT name FROM transaction_probe"))


@pytest.mark.usefixtures("probe_table")
@pytest.mark.parametrize(
    ("work", "allowed"),
    [
        (pending_add, False),
        (pending_change, False),
        (pending_delete, False),
        (flushed_add, False),
        (orm_update, False),
        (raw_update, False),
        (raw_merge, False),
        (committed_add, True),
        (discarded_add, True),
        (row_lock, True),
    ],
    ids=lambda value: value.__name__ if callable(value) else "",
)
async def test_a_publish_needs_a_transaction_without_writes(
    db_session: AsyncSession,
    mock_celery: MagicMock,
    work: Callable[[AsyncSession, Probe], Awaitable[None]],
    allowed: bool,
):
    await work(db_session, await ProbeFactory.create())

    with nullcontext() if allowed else pytest.raises(pytest.fail.Exception, match="Commit the transaction"):
        await publisher.publish(heartbeat_default_task)

    assert mock_celery.call_count == allowed


async def test_the_session_of_a_worker_is_watched(engine: AsyncEngine):
    # A worker service writes in the session of session_scope(), not in db_session.
    async with session_scope(bind=engine) as db:
        await db.execute(text("CREATE TEMP TABLE worker_probe (id int) ON COMMIT DROP"))
        await db.execute(text("INSERT INTO worker_probe VALUES (1)"))
        with pytest.raises(pytest.fail.Exception, match="Commit the transaction"):
            await publisher.publish(heartbeat_default_task)
