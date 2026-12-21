import re
import uuid
from importlib import import_module

import pytest
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, dialect
from sqlalchemy.schema import CreateIndex

import app.models
from app.core.db import NAMING_CONVENTION, Base
from app.utils.time import utc_now
from tests.architecture.source import APP_DIR


def test_model_registry_exports_all_mapped_classes():
    # A route can import a model that Alembic never sees. Load every feature in this test only.
    for path in (APP_DIR / "features").glob("*/models.py"):
        import_module(f"app.features.{path.parent.name}.models")
    registered = {getattr(app.models, name) for name in app.models.__all__}
    missing = {mapper.class_ for mapper in Base.registry.mappers} - registered
    assert not missing, f"Import these models in app/models.py and add them to __all__: {missing}"


def _btree_columns(index: Index) -> list[str]:
    options = index.dialect_options["postgresql"]
    if options["where"] is not None or options["using"] not in (False, None, "", "btree"):
        return []
    return [expr.name if isinstance(expr, Column) else "" for expr in index.expressions]


def _index_keys(table: Table) -> list[list[str]]:
    keys = [list(c.columns.keys()) for c in table.constraints if isinstance(c, PrimaryKeyConstraint | UniqueConstraint)]
    keys.extend(_btree_columns(index) for index in table.indexes)
    return keys


def _foreign_key_problems(table: Table) -> list[str]:
    problems = []
    indexes = _index_keys(table)
    for fk in sorted(table.foreign_key_constraints, key=lambda fk: str(fk.name)):
        columns = fk.column_keys
        if not any(set(key[: len(columns)]) == set(columns) for key in indexes):
            problems.append(f"{', '.join(columns)}: foreign key without an index")
        if fk.ondelete is None:
            problems.append(f"{', '.join(columns)}: specify ondelete")
    return problems


def _naming_problems(table: Table) -> list[str]:
    names = [table.name, *table.columns.keys()]
    problems = [f"{name}: use snake_case" for name in names if not re.fullmatch("[a-z][a-z0-9]*(_[a-z0-9]+)*", name)]
    return sorted(problems + _constraint_problems(table))


def _constraint_problems(table: Table) -> list[str]:
    problems = []
    for constraint in table.constraints:
        name = constraint.name
        if isinstance(constraint, CheckConstraint):
            if not re.fullmatch(rf"{re.escape(table.name)}_[a-z][a-z0-9_]*_check", str(name)):
                problems.append(f"{name}: give the check a short snake_case name")
        elif isinstance(constraint, PrimaryKeyConstraint | UniqueConstraint | ForeignKeyConstraint):
            expected = _constraint_name(table, constraint)
            if name != expected:
                problems.append(f"{name}: use {expected}")
    return sorted(problems)


def _constraint_name(table: Table, constraint: PrimaryKeyConstraint | UniqueConstraint | ForeignKeyConstraint) -> str:
    if isinstance(constraint, PrimaryKeyConstraint):
        return f"{table.name}_pkey"
    suffix = "key" if isinstance(constraint, UniqueConstraint) else "fkey"
    return f"{table.name}_{'_'.join(constraint.columns.keys())}_{suffix}"


def _index_problems(table: Table) -> list[str]:
    problems = []
    definitions = set()
    for index in sorted(table.indexes, key=lambda i: str(i.name)):
        expected = f"{table.name}_{'_'.join(index.columns.keys())}_idx"
        # Filters and expressions may need a distinct descriptive name.
        if index.name != expected and not _special_index_name(index, table.name):
            problems.append(f"{index.name}: use {expected}")
        definition = str(CreateIndex(index).compile(dialect=dialect())).partition(" ON ")[2]
        signature = (index.unique, definition)
        if signature in definitions:
            problems.append(f"{index.name}: duplicate index")
        definitions.add(signature)
    return problems


def _special_index_name(index: Index, table: str) -> bool:
    special = bool(index.dialect_kwargs) or any(not isinstance(expr, Column) for expr in index.expressions)
    return special and bool(re.fullmatch(rf"{re.escape(table)}_[a-z][a-z0-9_]*_idx", str(index.name)))


def _generator(default: object) -> object:
    value = getattr(default, "arg", None)
    return getattr(value, "__wrapped__", value)


def _key_problems(table: Table, column: Column) -> list[str]:
    problems = []
    if column.name != "id":
        problems.append(f"{column.name}: name the generated primary key id")
    checks = {
        c.name: " ".join(str(c.sqltext).lower().split()) for c in table.constraints if isinstance(c, CheckConstraint)
    }
    if checks.get(f"{table.name}_id_version_check") != "uuid_extract_version(id) is not distinct from 7":
        problems.append("id: require the UUIDv7 id_version check")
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


def _column_problems(column: Column) -> list[str]:
    problems = _timestamp_problems(column)
    if isinstance(column.type, Enum):
        problems.append(f"{column.name}: Enum; use String and a CheckConstraint")
    return problems


def _table_problems(table: Table) -> list[str]:
    problems = [] if table.schema == "public" else ["schema is not public"]
    key = list(table.primary_key.columns)
    if len(key) == 1 and not key[0].foreign_keys:
        problems.extend(_key_problems(table, key[0]))
    checks = {c.name for c in table.constraints if isinstance(c, CheckConstraint)}
    if "status" in table.c and (
        not isinstance(table.c.status.type, String) or f"{table.name}_status_check" not in checks
    ):
        problems.append("status: use String and a named status check")
    problems.extend(_foreign_key_problems(table))
    for column in table.columns:
        problems.extend(_column_problems(column))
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
        "id: require the UUIDv7 id_version check",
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
        "id: require the UUIDv7 id_version check",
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
    assert _naming_problems(table) + _index_problems(table) + _table_problems(table) == [], (
        "Follow the model conventions of .agents/rules/backend/database.md."
    )


def test_names_and_duplicate_indexes():
    table = Table(
        "BadName",
        MetaData(naming_convention=NAMING_CONVENTION),
        Column("ExternalId", Integer),
        UniqueConstraint("ExternalId", name="oops"),
        schema="public",
    )
    assert _naming_problems(table) == [
        "BadName: use snake_case",
        "ExternalId: use snake_case",
        "oops: use BadName_ExternalId_key",
    ]
    Index("wrong", table.c.ExternalId)
    Index(None, table.c.ExternalId)
    assert _index_problems(table) == ["wrong: use BadName_ExternalId_idx", "wrong: duplicate index"]


def test_composite_foreign_key_needs_one_covering_index():
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    Table(
        "parents",
        metadata,
        Column("tenant_id", UUID),
        Column("id", UUID),
        UniqueConstraint("tenant_id", "id"),
        schema="public",
    )
    child = Table(
        "children",
        metadata,
        Column("tenant_id", UUID),
        Column("parent_id", UUID),
        ForeignKeyConstraint(
            ["tenant_id", "parent_id"], ["public.parents.tenant_id", "public.parents.id"], ondelete="RESTRICT"
        ),
        schema="public",
    )
    Index(None, child.c.tenant_id)
    Index(None, child.c.parent_id)
    Index("children_active_idx", child.c.tenant_id, child.c.parent_id, postgresql_where=text("false"))
    assert _foreign_key_problems(child) == ["tenant_id, parent_id: foreign key without an index"]
    Index(None, child.c.tenant_id, child.c.parent_id)
    assert _naming_problems(child) + _index_problems(child) + _foreign_key_problems(child) == []


def test_generated_id_rejects_a_check_that_accepts_null():
    table = Table(
        "things",
        MetaData(naming_convention=NAMING_CONVENTION),
        Column("id", UUID, primary_key=True, default=uuid.uuid7, server_default=text("uuidv7()")),
        CheckConstraint("uuid_extract_version(id) = 7", name="id_version"),
        schema="public",
    )
    assert _table_problems(table) == ["id: require the UUIDv7 id_version check"]
