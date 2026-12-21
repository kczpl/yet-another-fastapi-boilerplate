from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.stats import QueryStats, query_stats
from app.features.items import repository
from app.utils.time import utc_now
from tests.factories.item import ItemFactory


class TestItemCrud:
    async def test_get_item_by_id(self, db_session: AsyncSession):
        item = await ItemFactory.create(name="Findable")

        found = await repository.get_item_by_id(db_session, item.id)

        assert found is not None
        assert found.name == "Findable"

    async def test_set_item_summary(self, db_session: AsyncSession):
        item = await ItemFactory.create(description="old", summary=None)

        assert not await repository.set_item_summary(db_session, item.id, "different", "stale")
        assert await repository.set_item_summary(db_session, item.id, "old", "the summary")
        assert not await repository.set_item_summary(db_session, item.id, "old", "duplicate")
        await db_session.refresh(item)

        assert item.summary == "the summary"

    async def test_list_items_with_count(self, db_session: AsyncSession):
        await ItemFactory.create(name="a")
        await ItemFactory.create(name="b")

        stats = QueryStats()
        with query_stats.set(stats):
            items, total = await repository.list_items_with_count(db_session, limit=10, offset=0)
        assert 0 < stats.count <= 2

        assert total == 2
        assert len(items) == 2

    async def test_equal_timestamps_have_stable_order(self, db_session: AsyncSession):
        timestamp = utc_now()
        first = await ItemFactory.create(created_at=timestamp)
        second = await ItemFactory.create(created_at=timestamp)

        page_one, _ = await repository.list_items_with_count(db_session, limit=1, offset=0)
        page_two, _ = await repository.list_items_with_count(db_session, limit=1, offset=1)

        assert [page_one[0].id, page_two[0].id] == sorted([first.id, second.id], reverse=True)

    async def test_repository_does_not_commit(self, db_session: AsyncSession):
        existing = await ItemFactory.create()
        existing_id = existing.id
        await db_session.commit()
        created = await repository.create_item(db_session, name="rolled back")
        created_id = created.id

        await db_session.rollback()

        assert await repository.get_item_by_id(db_session, created_id) is None
        assert await repository.get_item_by_id(db_session, existing_id) is not None

    async def test_database_generates_uuid7_and_defaults(self, db_session: AsyncSession):
        row = (
            await db_session.execute(
                text("INSERT INTO public.items (name) VALUES ('raw') RETURNING id, status, created_at")
            )
        ).one()

        assert row.id.version == 7
        assert row.status == "active"
        assert row.created_at.tzinfo is not None

    @pytest.mark.parametrize(
        ("values", "constraint"),
        [
            ({"id": UUID("00000000-0000-4000-8000-000000000001")}, "items_id_version_check"),
            ({"id": UUID(int=0)}, "items_id_version_check"),
            ({"name": " \t\n"}, "items_name_check"),
            ({"description": "x" * 10_001}, "items_description_check"),
            ({"status": "unknown"}, "items_status_check"),
        ],
        ids=["uuid4", "non_rfc_uuid", "blank_name", "long_description", "unknown_status"],
    )
    async def test_database_rejects_invalid_writes(self, db_session: AsyncSession, values: dict, constraint: str):
        insert = text(
            "INSERT INTO public.items (id, name, description, status) "
            "VALUES (coalesce(:id, uuidv7()), :name, :description, :status)"
        )
        valid = {"id": None, "name": "Valid", "description": None, "status": "active"}
        with pytest.raises(IntegrityError, match=constraint):
            await db_session.execute(insert, valid | values)
