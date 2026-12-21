import pytest

pytest.importorskip("pydantic_ai")

import asyncio
from unittest.mock import patch
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db import session_scope
from app.core.stats import QueryStats, query_stats
from app.features.items import repository
from app.features.items.agents.summarizer import TextSummary
from app.features.items.models import Item
from app.features.items.services.summarize import SummarizeItemService
from app.features.items.services.update import UpdateItemService
from app.workers.enqueue import enqueue_summarize_item
from tests.factories.item import ItemFactory
from tests.transaction_guard import ENQUEUE_BEFORE_COMMIT, Finding, TransactionGuard

SUMMARY = TextSummary(summary="A short summary.")


class TestSummarizeItemService:
    # The tests patch the async model wrapper, so no model is called.
    @patch("app.features.items.services.summarize.summarize_text", return_value=SUMMARY)
    async def test_summarize_stores_summary(self, mock_summarize, db_session: AsyncSession):
        item = await ItemFactory.create(description="long text", summary=None)

        result = await SummarizeItemService(db=db_session).call(item.id)

        assert result == {"item_id": item.id, "status": "summarized"}
        assert item.summary == "A short summary."
        mock_summarize.assert_awaited_once_with("long text")

    @patch("app.features.items.services.summarize.summarize_text")
    async def test_summarize_skips_already_summarized_item(self, mock_summarize, db_session: AsyncSession):
        item = await ItemFactory.create(summary="already done")

        result = await SummarizeItemService(db=db_session).call(item.id)

        assert result["status"] == "skipped"
        assert item.summary == "already done"
        mock_summarize.assert_not_called()

    @patch("app.features.items.services.summarize.summarize_text")
    async def test_summarize_skips_missing_item(self, mock_summarize, db_session: AsyncSession):
        result = await SummarizeItemService(db=db_session).call(UUID(int=0))

        assert result["status"] == "skipped"
        mock_summarize.assert_not_called()

    async def test_summarize_holds_no_transaction_during_model_call(self, db_session: AsyncSession):
        # An open transaction keeps a pool connection while the model runs.
        item = await ItemFactory.create(description="long text", summary=None)
        in_transaction_during_call = []

        async def fake_model(text: str) -> TextSummary:
            in_transaction_during_call.append(db_session.in_transaction())
            return SUMMARY

        with patch("app.features.items.services.summarize.summarize_text", side_effect=fake_model):
            await SummarizeItemService(db=db_session).call(item.id)

        assert in_transaction_during_call == [False]
        assert item.summary == "A short summary."


@pytest.fixture
async def committed_item(engine: AsyncEngine):
    async with session_scope(bind=engine) as db:
        item = await repository.create_item(db, name="race", description="old text")
    try:
        yield item.id
    finally:
        async with engine.begin() as conn:
            await conn.execute(delete(Item).where(Item.id == item.id))


async def test_edit_in_another_session_supersedes_the_summary(engine: AsyncEngine, committed_item: UUID):
    async def edit_during_call(text: str) -> TextSummary:
        async with AsyncSession(engine) as editor:
            await UpdateItemService(editor).call(committed_item, description="new text")
        return SUMMARY

    with patch("app.features.items.services.summarize.summarize_text", side_effect=edit_during_call):
        async with session_scope(bind=engine) as worker:
            result = await SummarizeItemService(worker).call(committed_item)
    assert result["status"] == "skipped"
    async with AsyncSession(engine) as reader:
        item = await reader.get(Item, committed_item)
        assert item is not None
        assert item.description == "new text"
        assert item.summary is None


async def test_competing_workers_store_one_result(engine: AsyncEngine, committed_item: UUID):
    ready = asyncio.Barrier(2)

    async def predict(text: str) -> TextSummary:
        await ready.wait()
        return SUMMARY

    async def summarize():
        stats = QueryStats()
        with query_stats.set(stats):
            async with session_scope(bind=engine) as worker:
                result = await SummarizeItemService(worker).call(committed_item)
        return result["status"], stats.count

    with patch("app.features.items.services.summarize.summarize_text", side_effect=predict):
        async with asyncio.timeout(5):
            outcomes = await asyncio.gather(summarize(), summarize())
    assert sorted(outcomes) == [("skipped", 2), ("summarized", 2)]
    async with AsyncSession(engine) as reader:
        item = await reader.get(Item, committed_item)
        assert item is not None
        assert item.summary == SUMMARY.summary


async def test_write_of_a_real_app_module_is_found(db_session: AsyncSession, transaction_guard: TransactionGuard):
    # The other cases rename their code objects. This one checks the paths of a real service.
    item = await ItemFactory.create(description="long text", summary=None)
    with patch("app.features.items.services.summarize.summarize_text", return_value=SUMMARY):
        await SummarizeItemService(db_session).call(item.id)

    await enqueue_summarize_item(item.id)

    publisher = "tests/features/items/services/test_summarize.py::test_write_of_a_real_app_module_is_found"
    assert transaction_guard.findings == [Finding(ENQUEUE_BEFORE_COMMIT, publisher)]
    transaction_guard.findings.clear()
