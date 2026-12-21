import re
import sqlite3
from collections import defaultdict

import pytest

from app.core.storage import connection
from scripts.storage import migrate


def _index_problems(db: sqlite3.Connection, table: str) -> list[str]:
    problems = []
    indexes = []
    for _, name, _, origin, partial in db.execute("SELECT * FROM pragma_index_list(?)", (table,)):
        if origin == "c" and not re.fullmatch(rf"{re.escape(table)}_[a-z][a-z0-9_]*_idx", name):
            problems.append(f"{name}: use {table}_<columns>_idx")
        if not partial:
            indexes.append([row[2] for row in db.execute("SELECT * FROM pragma_index_info(?) ORDER BY seqno", (name,))])
    return problems + _unindexed_keys(db, table, indexes)


def _unindexed_keys(db: sqlite3.Connection, table: str, indexes: list[list[str]]) -> list[str]:
    problems = []
    keys = defaultdict(list)
    for key, column in db.execute('SELECT id, "from" FROM pragma_foreign_key_list(?) ORDER BY id, seq', (table,)):
        keys[key].append(column)
    for columns in keys.values():
        if not any(set(index[: len(columns)]) == set(columns) for index in indexes):
            problems.append(f"{table}: index the foreign key {columns}")
    return problems


def _schema_problems(db: sqlite3.Connection) -> list[str]:
    problems = []
    tables = db.execute(
        "SELECT name, strict FROM pragma_table_list WHERE schema='main' AND type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name"
    )
    for table, strict in tables:
        if not strict:
            problems.append(f"{table}: use STRICT")
        columns = db.execute("SELECT name FROM pragma_table_xinfo(?)", (table,))
        for name in [table, *(row[0] for row in columns)]:
            if not re.fullmatch("[a-z][a-z0-9]*(_[a-z0-9]+)*", name):
                problems.append(f"{name}: use snake_case")
        problems.extend(_index_problems(db, table))
    return problems


def test_migrated_schema_follows_storage_rules():
    migrate()
    with connection() as db:
        assert _schema_problems(db) == []
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]


def test_schema_checks_cover_composite_keys_and_partial_indexes():
    with connection(create=True) as db:
        db.executescript("""
            CREATE TABLE BadTable(BadColumn TEXT);
            CREATE TABLE parents(tenant_id TEXT, id TEXT, PRIMARY KEY(tenant_id,id)) STRICT;
            CREATE TABLE children(tenant_id TEXT NOT NULL, parent_id TEXT NOT NULL,
                FOREIGN KEY(tenant_id,parent_id) REFERENCES parents(tenant_id,id) ON DELETE CASCADE) STRICT;
            CREATE INDEX wrong ON children(tenant_id,parent_id) WHERE 0;
        """)
        assert _schema_problems(db) == [
            "BadTable: use STRICT",
            "BadTable: use snake_case",
            "BadColumn: use snake_case",
            "wrong: use children_<columns>_idx",
            "children: index the foreign key ['tenant_id', 'parent_id']",
        ]
        db.executescript("""
            DROP TABLE BadTable;
            DROP INDEX wrong;
            CREATE INDEX children_tenant_id_parent_id_idx ON children(tenant_id,parent_id);
        """)
        assert _schema_problems(db) == []
        db.execute("INSERT INTO parents VALUES ('a','one')")
        db.execute("INSERT INTO children VALUES ('a','one')")
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            db.execute("INSERT INTO children VALUES ('b','one')")
