"""Alembic compares CHECK names. Ask the same PostgreSQL server to render both definitions."""

from sqlalchemy import CheckConstraint, MetaData, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from sqlalchemy.schema import AddConstraint, CreateTable

import app.models  # noqa: F401  # Load the same model registry as Alembic.
from app.core.db import Base

_CHECKS = text("""
    SELECT c.conname, pg_get_constraintdef(c.oid)
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    WHERE c.contype = 'c' AND t.relnamespace = to_regnamespace(:schema) AND t.relname = :table
""")


async def _checks(conn: AsyncConnection, schema: str, table: str) -> dict[str, str]:
    result = await conn.execute(_CHECKS, {"schema": schema, "table": table})
    return dict(result.all())


async def test_migrations_match_model_checks(engine: AsyncEngine):
    # The connection rolls back all comparison DDL on close. Application tables come from Alembic.
    async with engine.connect() as conn:
        await conn.execute(text("CREATE SCHEMA model_checks"))
        metadata = MetaData()
        for model in Base.metadata.tables.values():
            # AddConstraint changes its table. Use a copy and add staged checks after CREATE TABLE.
            table = model.to_metadata(metadata, schema="model_checks")
            staged = [
                AddConstraint(c)
                for c in table.constraints
                if isinstance(c, CheckConstraint) and c.dialect_kwargs.get("postgresql_not_valid")
            ]
            await conn.execute(CreateTable(table, include_foreign_key_constraints=[]))
            for statement in staged:
                await conn.execute(statement)
            actual = await _checks(conn, "public", table.name)
            expected = await _checks(conn, "model_checks", table.name)
            assert actual == expected, (
                f"{table.name}: match the CHECK expression and validation state, then test invalid writes"
            )
