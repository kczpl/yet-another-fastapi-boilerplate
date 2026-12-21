import asyncio
from logging.config import fileConfig

from alembic import context
from alembic.runtime.environment import NameFilterParentNames
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models  # noqa: F401  # registers every model on Base.metadata
from app.core.db import Base, connect_args, to_psycopg_url
from app.core.extras import database_config

config = context.config

# Use the same env / .env settings as the app; ConfigParser needs escaped percent signs.
config.set_main_option("sqlalchemy.url", to_psycopg_url(database_config.DATABASE_URL).replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def include_name(name: str | None, type_: str, parent_names: NameFilterParentNames) -> bool:
    # Alembic represents the connection's default schema as None. Resolve that
    # alias so a role with a custom search_path cannot redirect schema inspection.
    default_schema = context.get_context().dialect.default_schema_name
    if type_ == "schema":
        return (name or default_schema) == "public"
    if type_ == "table":
        schema = parent_names["schema_name"] or default_schema
        return f"{schema}.{name}" in target_metadata.tables
    return True


def run_migrations_for_schema(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema="public",
        include_schemas=True,
        include_name=include_name,
        compare_server_default=True,
        # All checks have names. Review changes to their expressions by hand.
        autogenerate_plugins=["alembic.autogenerate.*", "alembic.ext.checkconstraint_byname"],
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args("migrations", lock_ms=database_config.MIGRATION_LOCK_TIMEOUT_MS),
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(run_migrations_for_schema)
    finally:
        await connectable.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        version_table_schema="public",
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
