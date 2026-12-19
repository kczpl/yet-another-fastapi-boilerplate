"""One synchronous connection per use case, owned by its calling thread."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from time import perf_counter

from pydantic import Field

from app.core.config import Config
from app.core.stats import query_stats


class StorageConfig(Config):
    SQLITE_PATH: Path = Path("data/app.sqlite3")
    SQLITE_BUSY_MS: int = Field(default=2000, gt=0)


storage = StorageConfig()


@contextmanager
def connection(*, create: bool = False) -> Generator[sqlite3.Connection]:
    path = storage.SQLITE_PATH.resolve()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    mode = "rwc" if create else "rw"
    url = f"{path.as_uri()}?mode={mode}"
    with closing(sqlite3.connect(url, uri=True, timeout=storage.SQLITE_BUSY_MS / 1000, autocommit=True)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        if create and db.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
            raise RuntimeError("SQLite needs WAL on a local disk")
        yield db


@contextmanager
def transaction(*, create: bool = False) -> Generator[sqlite3.Connection]:
    with connection(create=create) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        finally:
            if db.in_transaction:
                db.execute("ROLLBACK")


def query(db: sqlite3.Connection, sql: str, values: tuple = ()) -> list[tuple]:
    # Fetch bounded results in the same thread. Count failed statements too.
    start = perf_counter()
    try:
        return db.execute(sql, values).fetchall()
    finally:
        if stats := query_stats.get():
            elapsed = perf_counter() - start
            stats.count += 1
            stats.seconds += elapsed
            stats.slowest = max(stats.slowest, elapsed)
