import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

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


def test_concurrent_writers_claim_the_last_unit_once(monkeypatch):
    monkeypatch.setattr(storage, "SQLITE_BUSY_MS", 2000)
    with transaction(create=True) as db:
        db.execute("CREATE TABLE inventory(stock INTEGER NOT NULL CHECK(stock >= 0)) STRICT")
        db.execute("INSERT INTO inventory VALUES(1)")
    ready = Barrier(2, timeout=5)

    def claim():
        ready.wait()
        with transaction() as writer:
            return writer.execute("UPDATE inventory SET stock=stock-1 WHERE stock > 0 RETURNING stock").fetchall()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(claim) for _ in range(2)]
        assert sorted(job.result() for job in results) == [[], [(0,)]]
    with connection() as reader:
        assert reader.execute("SELECT stock FROM inventory").fetchone() == (0,)
