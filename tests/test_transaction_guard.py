import pytest

pytest.importorskip("celery")

from collections.abc import Awaitable, Callable
from pathlib import Path
from types import FunctionType
from unittest.mock import MagicMock, patch
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import db
from app.core.db import AppSession, on_commit, session_scope
from app.features.items import repository
from app.features.items.models import Item
from app.workers.enqueue import enqueue_summarize_item
from tests.factories.item import ItemFactory
from tests.transaction_guard import ENQUEUE_BEFORE_COMMIT, ENQUEUE_BEFORE_COMMIT_ALLOWED, Finding, TransactionGuard

# The guard tells application code from test code by the file name of the frame.
APP_FILE = Path(__file__).parents[1] / "app/features/items/services/guard_probe.py"
PUBLISHER = "app/features/items/services/guard_probe.py::publish"


async def flushed_write(db: AsyncSession, item_id: UUID) -> None:
    db.add(Item(name="Queued"))
    await db.flush()
    await enqueue_summarize_item(item_id)


async def pending_add(db: AsyncSession, item_id: UUID) -> None:
    db.add(Item(name="Queued"))
    await enqueue_summarize_item(item_id)


async def repository_write(db: AsyncSession, item_id: UUID) -> None:
    await repository.create_item(db, name="Queued")
    await enqueue_summarize_item(item_id)


async def dirty_attribute(db: AsyncSession, item_id: UUID) -> None:
    item = await repository.get_item_by_id(db, item_id)
    assert item is not None
    item.name = "Changed"
    await enqueue_summarize_item(item_id)


async def pending_delete(db: AsyncSession, item_id: UUID) -> None:
    await db.delete(await db.get_one(Item, item_id))
    await enqueue_summarize_item(item_id)


async def raw_sql_write(db: AsyncSession, item_id: UUID) -> None:
    await db.execute(text("UPDATE items SET name = 'Changed' WHERE id = :id"), {"id": item_id})
    await enqueue_summarize_item(item_id)


async def raw_sql_read(db: AsyncSession, item_id: UUID) -> None:
    await db.execute(text("SELECT name FROM items WHERE id = :id"), {"id": item_id})
    await enqueue_summarize_item(item_id)


async def rolled_back_write(db: AsyncSession, item_id: UUID) -> None:
    db.add(Item(name="Discarded"))
    await db.flush()
    await db.rollback()
    await enqueue_summarize_item(item_id)


async def row_lock(db: AsyncSession, item_id: UUID) -> None:
    await repository.get_item_for_update(db, item_id)
    await enqueue_summarize_item(item_id)


async def enqueue_only(_db: AsyncSession, item_id: UUID) -> None:
    await enqueue_summarize_item(item_id)


async def queue_on_commit(db: AsyncSession, item_id: UUID) -> None:
    db.add(Item(name="Queued"))
    on_commit(db, enqueue_summarize_item, item_id)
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
    item = await ItemFactory.create()

    await publish(db_session, item.id)

    mock_celery.assert_called_once_with((str(item.id),), {})
    assert transaction_guard.findings == ([Finding(ENQUEUE_BEFORE_COMMIT, PUBLISHER)] if found else [])
    transaction_guard.findings.clear()


async def test_listed_publisher_is_no_finding(
    db_session: AsyncSession, transaction_guard: TransactionGuard, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setitem(ENQUEUE_BEFORE_COMMIT_ALLOWED, PUBLISHER, "The task locks the row.")
    item = await ItemFactory.create()

    await flushed_write(db_session, item.id)

    assert db_session.sync_session in transaction_guard.app_writers
    assert transaction_guard.findings == []


async def test_uncommitted_writes_of_the_test_setup_do_not_count(
    db_session: AsyncSession, transaction_guard: TransactionGuard, mock_celery: MagicMock
):
    # A test writes through factories and through the repository. The caller of the repository decides.
    item = await repository.create_item(db_session, name="Setup")
    await ItemFactory.create()
    assert db_session.in_transaction()

    await enqueue_only(db_session, item.id)

    mock_celery.assert_called_once_with((str(item.id),), {})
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
    item = await ItemFactory.create()

    async with session_scope() as session:
        await flushed_write(session, item.id)

    assert transaction_guard.findings == [Finding(ENQUEUE_BEFORE_COMMIT, PUBLISHER)]
    transaction_guard.findings.clear()


async def test_write_of_a_real_app_module_is_found(db_session: AsyncSession, transaction_guard: TransactionGuard):
    # The other cases rename their code objects. This one checks the paths of a real service.
    pytest.importorskip("pydantic_ai")
    from app.features.items.agents.summarizer import TextSummary
    from app.features.items.services.summarize import SummarizeItemService

    item = await ItemFactory.create(description="long text", summary=None)
    summary = TextSummary(title="Title", summary="Short.", keywords=["alpha"])
    with patch("app.features.items.services.summarize.summarize_text", return_value=summary):
        await SummarizeItemService(db_session).call(item.id)

    await enqueue_summarize_item(item.id)

    publisher = "tests/test_transaction_guard.py::test_write_of_a_real_app_module_is_found"
    assert transaction_guard.findings == [Finding(ENQUEUE_BEFORE_COMMIT, publisher)]
    transaction_guard.findings.clear()
