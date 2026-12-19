import pytest

pytest.importorskip("celery")

from collections.abc import Awaitable, Callable
from pathlib import Path
from types import FunctionType
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import db
from app.core.db import AppSession, on_commit, session_scope
from app.workers import publisher
from app.workers.registry import heartbeat_default_task
from tests.factories.probe import Probe, ProbeFactory
from tests.transaction_guard import ENQUEUE_BEFORE_COMMIT, ENQUEUE_BEFORE_COMMIT_ALLOWED, Finding, TransactionGuard

pytestmark = pytest.mark.usefixtures("probe_table")

# The guard tells application code from test code by the file name of the frame.
APP_FILE = Path(__file__).parents[1] / "app/features/probe/services/guard_probe.py"
PUBLISHER = "app/features/probe/services/guard_probe.py::publish"


async def _create_probe(db: AsyncSession) -> Probe:
    row = Probe(name="Queued")
    db.add(row)
    await db.flush()
    return row


_create_probe.__code__ = _create_probe.__code__.replace(co_filename=str(APP_FILE.parent.parent / "repository.py"))


async def flushed_write(db: AsyncSession, row_id: UUID) -> None:
    db.add(Probe(name="Queued"))
    await db.flush()
    await publisher.publish(heartbeat_default_task)


async def pending_add(db: AsyncSession, row_id: UUID) -> None:
    db.add(Probe(name="Queued"))
    await publisher.publish(heartbeat_default_task)


async def repository_write(db: AsyncSession, row_id: UUID) -> None:
    await _create_probe(db)
    await publisher.publish(heartbeat_default_task)


async def dirty_attribute(db: AsyncSession, row_id: UUID) -> None:
    row = await db.get(Probe, row_id)
    assert row is not None
    row.name = "Changed"
    await publisher.publish(heartbeat_default_task)


async def pending_delete(db: AsyncSession, row_id: UUID) -> None:
    await db.delete(await db.get_one(Probe, row_id))
    await publisher.publish(heartbeat_default_task)


async def raw_sql_write(db: AsyncSession, row_id: UUID) -> None:
    await db.execute(text("UPDATE transaction_probe SET name = 'Changed' WHERE id = :id"), {"id": row_id})
    await publisher.publish(heartbeat_default_task)


async def raw_sql_read(db: AsyncSession, row_id: UUID) -> None:
    await db.execute(text("SELECT name FROM transaction_probe WHERE id = :id"), {"id": row_id})
    await publisher.publish(heartbeat_default_task)


async def rolled_back_write(db: AsyncSession, row_id: UUID) -> None:
    db.add(Probe(name="Discarded"))
    await db.flush()
    await db.rollback()
    await publisher.publish(heartbeat_default_task)


async def row_lock(db: AsyncSession, row_id: UUID) -> None:
    await db.get_one(Probe, row_id, with_for_update=True)
    await publisher.publish(heartbeat_default_task)


async def enqueue_only(_db: AsyncSession, row_id: UUID) -> None:
    await publisher.publish(heartbeat_default_task)


async def queue_on_commit(db: AsyncSession, row_id: UUID) -> None:
    db.add(Probe(name="Queued"))
    on_commit(db, publisher.publish, heartbeat_default_task)
    await db.commit()


def _as_app_code(publish: FunctionType) -> None:
    publish.__code__ = publish.__code__.replace(co_filename=str(APP_FILE), co_qualname="publish")


for _publish in (
    flushed_write,
    pending_add,
    repository_write,
    dirty_attribute,
    pending_delete,
    raw_sql_write,
    raw_sql_read,
    rolled_back_write,
    row_lock,
    enqueue_only,
    queue_on_commit,
):
    _as_app_code(_publish)


@pytest.mark.parametrize(
    ("publish", "found"),
    [
        (flushed_write, True),
        (pending_add, True),
        (repository_write, True),
        (dirty_attribute, True),
        (pending_delete, True),
        (raw_sql_write, True),
        (raw_sql_read, False),
        (rolled_back_write, False),
        (row_lock, False),
        (enqueue_only, False),
        (queue_on_commit, False),
    ],
    ids=lambda value: value.__name__ if callable(value) else str(value).lower(),
)
async def test_task_queued_over_uncommitted_app_writes_is_a_finding(
    db_session: AsyncSession,
    transaction_guard: TransactionGuard,
    mock_celery: MagicMock,
    publish: Callable[[AsyncSession, UUID], Awaitable[None]],
    found: bool,
):
    row = await ProbeFactory.create()

    await publish(db_session, row.id)

    mock_celery.assert_called_once_with(args=(), headers={})
    assert transaction_guard.findings == ([Finding(ENQUEUE_BEFORE_COMMIT, PUBLISHER)] if found else [])
    transaction_guard.findings.clear()


async def test_listed_publisher_is_no_finding(
    db_session: AsyncSession, transaction_guard: TransactionGuard, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setitem(ENQUEUE_BEFORE_COMMIT_ALLOWED, PUBLISHER, "The task locks the row.")
    row = await ProbeFactory.create()

    await flushed_write(db_session, row.id)

    assert db_session.sync_session in transaction_guard.app_writers
    assert transaction_guard.findings == []


async def test_uncommitted_writes_of_the_test_setup_do_not_count(
    db_session: AsyncSession, transaction_guard: TransactionGuard, mock_celery: MagicMock
):
    # A test writes through factories and through the repository. The caller of the repository decides.
    row = await _create_probe(db_session)
    await ProbeFactory.create()
    assert db_session.in_transaction()

    await enqueue_only(db_session, row.id)

    mock_celery.assert_called_once_with(args=(), headers={})
    assert not transaction_guard.app_writers
    assert transaction_guard.findings == []


async def test_worker_session_is_watched(
    db_session: AsyncSession, transaction_guard: TransactionGuard, monkeypatch: pytest.MonkeyPatch
):
    # A worker service writes in the session of session_scope(), not in db_session.
    sessions = async_sessionmaker(
        db_session.bind, class_=AppSession, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    monkeypatch.setattr(db, "SessionLocal", sessions)
    row = await ProbeFactory.create()

    async with session_scope() as session:
        await flushed_write(session, row.id)

    assert transaction_guard.findings == [Finding(ENQUEUE_BEFORE_COMMIT, PUBLISHER)]
    transaction_guard.findings.clear()
