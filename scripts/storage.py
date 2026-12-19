"""Apply numbered SQL files or copy a consistent SQLite snapshot."""

import argparse
import hashlib
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.storage import storage, transaction

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def revisions(folder: Path) -> list[tuple[str, str]]:
    files = sorted(folder.glob("*.sql"))
    result = []
    for number, path in enumerate(files, start=1):
        if not re.fullmatch(rf"{number:04d}_[a-z0-9_]+\.sql", path.name):
            raise ValueError(f"Expected {number:04d}_name.sql, got {path.name}")
        result.append((path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
    return result


def _allow_ddl(action: int, *_args) -> int:
    # A migration must not commit outside the history transaction.
    return (
        sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT) else sqlite3.SQLITE_OK
    )


def migrate(folder: Path = MIGRATIONS) -> None:
    expected = revisions(folder)
    with transaction(create=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY, checksum TEXT NOT NULL) STRICT")
        applied = db.execute("SELECT name, checksum FROM schema_migrations ORDER BY name").fetchall()
        if expected[: len(applied)] != applied:
            raise ValueError("Restore the applied SQL files and create a new revision")
        for name, digest in expected[len(applied) :]:
            sql = (folder / name).read_bytes()
            if hashlib.sha256(sql).hexdigest() != digest:
                raise ValueError(f"Migration changed during execution: {name}")
            db.set_authorizer(_allow_ddl)
            try:
                db.executescript(sql.decode())
            finally:
                db.set_authorizer(None)
            db.execute("INSERT INTO schema_migrations VALUES (?,?)", (name, digest))
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Migration broke a foreign key")


def copy_database(source: Path, destination: Path) -> None:
    # Never overwrite a database or attach a new file to an old WAL.
    if any(Path(f"{destination}{suffix}").exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError(f"Choose an unused path: {destination}")
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        snapshot = Path(temp) / "copy.db"
        snapshot.touch(mode=0o600)
        uri = f"{source.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as src, closing(sqlite3.connect(snapshot)) as dst:
            src.execute("SELECT name, checksum FROM schema_migrations LIMIT 1")
            src.backup(dst)
            if (
                dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]
                or dst.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Invalid SQLite snapshot")
        os.link(snapshot, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("migrate")
    commands.add_parser("backup").add_argument("destination", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("source", type=Path)
    restore.add_argument("destination", type=Path, nargs="?", default=storage.SQLITE_PATH)
    args = parser.parse_args()
    if args.action == "migrate":
        migrate()
    elif args.action == "backup":
        copy_database(storage.SQLITE_PATH, args.destination)
    else:
        copy_database(args.source, args.destination)


if __name__ == "__main__":
    main()
