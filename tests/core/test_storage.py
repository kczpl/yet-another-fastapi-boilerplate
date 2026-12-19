import sqlite3

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.storage import connection, storage, transaction
from app.main import app
from scripts.storage import migrate


async def test_readiness_does_not_create_a_database():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/ready")).status_code == 503
        assert (await client.get("/up")).status_code == 200
    assert not storage.SQLITE_PATH.exists()


def test_rollback_and_independent_connections():
    migrate()
    with transaction() as db:
        db.execute("CREATE TABLE probe(id INTEGER PRIMARY KEY) STRICT")
    with pytest.raises(sqlite3.IntegrityError):
        _duplicate_id()
    with connection() as reader:
        assert reader.execute("SELECT id FROM probe").fetchall() == []


def _duplicate_id():
    with transaction() as db:
        db.execute("INSERT INTO probe VALUES(1)")
        with connection() as reader:
            assert reader.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert reader.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert reader.execute("PRAGMA busy_timeout").fetchone() == (40,)
            assert reader.execute("SELECT id FROM probe").fetchall() == []
        db.execute("INSERT INTO probe VALUES(1)")
