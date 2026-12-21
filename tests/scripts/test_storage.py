import sqlite3
from pathlib import Path

import pytest

from app.core.storage import connection, storage
from scripts.storage import copy_database, migrate


@pytest.fixture
def sql(tmp_path: Path) -> Path:
    script = tmp_path / "0001_probe.sql"
    script.write_text("CREATE TABLE probe(id INTEGER PRIMARY KEY) STRICT;")
    return script


def test_applied_migration_cannot_change(sql: Path):
    migrate(sql.parent)
    migrate(sql.parent)
    sql.write_text("DROP TABLE probe;")
    with pytest.raises(ValueError, match="Restore"):
        migrate(sql.parent)
    with connection() as db:
        assert db.execute("SELECT * FROM probe").fetchall() == []
    sql.unlink()
    with pytest.raises(ValueError, match="Restore"):
        migrate(sql.parent)


def test_migration_numbers_cannot_skip(sql: Path):
    sql.rename(sql.with_name("0002_probe.sql"))
    with pytest.raises(ValueError, match="0001"):
        migrate(sql.parent)


@pytest.mark.parametrize("bad", ["INSERT INTO missing VALUES(1);", "COMMIT;"])
def test_failed_migration_rolls_back_sql_and_history(sql: Path, bad: str):
    migrate(sql.parent)
    sql.with_name("0002_change.sql").write_text("INSERT INTO probe VALUES(42);" + bad)
    with pytest.raises(sqlite3.DatabaseError):
        migrate(sql.parent)
    with connection() as db:
        assert db.execute("SELECT count(*) FROM schema_migrations").fetchone() == (1,)
        assert db.execute("SELECT * FROM probe").fetchall() == []


def test_backup_includes_wal_and_cannot_overwrite_existing_files(sql: Path, monkeypatch):
    snapshot = sql.parent / "snapshot.db"
    restored = sql.parent / "restored.db"
    migrate(sql.parent)
    with connection() as db:
        db.execute("INSERT INTO probe VALUES(7)")
        copy_database(storage.SQLITE_PATH, snapshot)
        db.execute("DELETE FROM probe")
    with pytest.raises(FileExistsError):
        copy_database(snapshot, storage.SQLITE_PATH)
    copy_database(snapshot, restored)
    monkeypatch.setattr(storage, "SQLITE_PATH", restored)
    with connection() as db:
        assert db.execute("SELECT id FROM probe").fetchall() == [(7,)]


def test_bad_backup_leaves_no_destination(sql: Path):
    with pytest.raises(sqlite3.DatabaseError):
        copy_database(sql, storage.SQLITE_PATH)
    assert not storage.SQLITE_PATH.exists()


def test_upgrade_preserves_existing_rows(sql: Path):
    migrate(sql.parent)
    with connection() as db:
        db.execute("INSERT INTO probe VALUES(7)")
    sql.with_name("0002_status.sql").write_text(
        "ALTER TABLE probe ADD COLUMN status TEXT NOT NULL DEFAULT 'open' "
        "CONSTRAINT probe_status_check CHECK (status IN ('open', 'closed'));"
    )
    migrate(sql.parent)
    with connection() as db:
        assert db.execute("SELECT * FROM probe").fetchall() == [(7, "open")]
        with pytest.raises(sqlite3.IntegrityError, match="probe_status_check"):
            db.execute("UPDATE probe SET status='bad'")
