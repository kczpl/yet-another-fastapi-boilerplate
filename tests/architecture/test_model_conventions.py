import uuid
from importlib import import_module

import pytest
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

import app.models
from app.core.db import Base
from app.utils.time import utc_now
from tests.architecture.source import APP_DIR


def test_model_registry_exports_all_mapped_classes():
    # A route can import a model that Alembic never sees. Load every feature in this test only.
    for path in (APP_DIR / "features").glob("*/models.py"):
        import_module(f"app.features.{path.parent.name}.models")
    registered = {getattr(app.models, name) for name in app.models.__all__}
    missing = {mapper.class_ for mapper in Base.registry.mappers} - registered
    assert not missing, f"Import these models in app/models.py and add them to __all__: {missing}"


def _leading_columns(table: Table) -> list[Column]:
    keys = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, PrimaryKeyConstraint | UniqueConstraint)
    ]
    return [next(iter(group.columns)) for group in [*table.indexes, *keys] if len(group.columns)]


def _generator(default: object) -> object:
    value = getattr(default, "arg", None)
    return getattr(value, "__wrapped__", value)


def _key_problems(column: Column) -> list[str]:
    problems = []
    if not (isinstance(column.type, Uuid) and column.type.as_uuid and column.type.native_uuid):
        problems.append(f"{column.name}: use native UUID(as_uuid=True)")
    if _generator(column.default) is not uuid.uuid7 or str(_generator(column.server_default)) != "uuidv7()":
        problems.append(f"{column.name}: primary key without uuid7 and uuidv7() defaults")
    return problems


def _timestamp_problems(column: Column) -> list[str]:
    problems = []
    if isinstance(column.type, DateTime) and not column.type.timezone:
        problems.append(f"{column.name}: DateTime without timezone")
    if column.name not in {"created_at", "updated_at"}:
        return problems
    if (
        not isinstance(column.type, DateTime)
        or column.nullable
        or _generator(column.default) is not utc_now
        or str(_generator(column.server_default)) != "now()"
    ):
        problems.append(f"{column.name}: use non-null DateTime with utc_now and now() defaults")
    if column.name == "updated_at" and _generator(column.onupdate) is not utc_now:
        problems.append("updated_at: set onupdate=utc_now")
    return problems


def _column_problems(table: Table, column: Column) -> list[str]:
    problems = _timestamp_problems(column)
    if isinstance(column.type, Enum):
        problems.append(f"{column.name}: Enum; use String and a CheckConstraint")
    # PostgreSQL does not index a foreign key column by itself.
    if column.foreign_keys and not any(leading is column for leading in _leading_columns(table)):
        problems.append(f"{column.name}: foreign key without an index")
    if any(fk.ondelete is None for fk in column.foreign_keys):
        problems.append(f"{column.name}: specify ondelete")
    return problems


def _table_problems(table: Table) -> list[str]:
    problems = [] if table.schema == "public" else ["schema is not public"]
    key = list(table.primary_key.columns)
    if len(key) == 1 and not key[0].foreign_keys:
        problems.extend(_key_problems(key[0]))
    checks = {c.name for c in table.constraints if isinstance(c, CheckConstraint)}
    if "status" in table.c and (
        not isinstance(table.c.status.type, String) or f"{table.name}_status_check" not in checks
    ):
        problems.append("status: use String and a named status check")
    for column in table.columns:
        problems.extend(_column_problems(table, column))
    return problems


def test_finds_each_convention_problem():
    metadata = MetaData()
    Table("parents", metadata, Column("id", Integer, primary_key=True), schema="public")
    bad = Table(
        "children",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("uuidv7()")),
        Column("parent_id", Integer, ForeignKey("public.parents.id")),
        Column("created_at", DateTime()),
        Column("kind", Enum("a", "b", name="kind")),
    )

    assert _table_problems(bad) == [
        "schema is not public",
        "id: primary key without uuid7 and uuidv7() defaults",
        "parent_id: foreign key without an index",
        "parent_id: specify ondelete",
        "created_at: DateTime without timezone",
        "created_at: use non-null DateTime with utc_now and now() defaults",
        "kind: Enum; use String and a CheckConstraint",
    ]


def test_generators_cannot_hide_a_wrong_key_type_or_missing_checks():
    bad = Table(
        "records",
        MetaData(),
        Column("id", String, primary_key=True, default=uuid.uuid7, server_default=text("uuidv7()")),
        Column("status", String),
        Column("updated_at", DateTime(timezone=True)),
        schema="public",
    )
    assert _table_problems(bad) == [
        "id: use native UUID(as_uuid=True)",
        "status: use String and a named status check",
        "updated_at: use non-null DateTime with utc_now and now() defaults",
        "updated_at: set onupdate=utc_now",
    ]


def test_an_indexed_foreign_key_can_be_the_primary_key():
    metadata = MetaData()
    Table("parents", metadata, Column("id", UUID, primary_key=True), schema="public")
    child = Table(
        "details",
        metadata,
        Column("parent_id", UUID, ForeignKey("public.parents.id", ondelete="CASCADE"), primary_key=True),
        schema="public",
    )
    assert _table_problems(child) == []


@pytest.mark.parametrize("table", Base.metadata.sorted_tables, ids=lambda table: table.name)
def test_model_follows_the_database_conventions(table: Table):
    assert _table_problems(table) == [], "Follow the model conventions of .agents/rules/backend/database.md."
