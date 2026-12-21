import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import Base


def _upgrade_items(conn: Connection):
    # Only these two revisions use schema-aware Alembic operations. Keep public untouched.
    conn.execution_options(schema_translate_map={"public": "old_items"})
    conn.execute(text("CREATE SCHEMA old_items"))
    scripts = ScriptDirectory.from_config(Config("alembic/alembic.ini"))
    initial = scripts.get_revision("0001_initial")
    checks = scripts.get_revision("c9af666f2e26")
    assert initial is not None
    assert checks is not None
    context = MigrationContext.configure(conn, opts={"target_metadata": Base.metadata})
    with Operations.context(context):
        initial.module.upgrade()
        conn.execute(text("INSERT INTO old_items.items (name) VALUES ('ok'), ('   ')"))
        with pytest.raises(IntegrityError, match="items_name_check"), conn.begin_nested():
            checks.module.upgrade()
        # A deployment needs an explicit repair decision for legacy rows.
        conn.execute(text("UPDATE old_items.items SET name = 'fixed' WHERE name = '   '"))
        checks.module.upgrade()
        assert conn.scalars(text("SELECT name FROM old_items.items ORDER BY name")).all() == ["fixed", "ok"]
        with pytest.raises(IntegrityError, match="items_name_check"), conn.begin_nested():
            conn.execute(text("INSERT INTO old_items.items (name) VALUES (' ')"))


async def test_upgrade_with_existing_items(engine: AsyncEngine):
    async with engine.connect() as conn:
        await conn.run_sync(_upgrade_items)
