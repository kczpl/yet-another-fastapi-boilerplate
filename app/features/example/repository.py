from sqlite3 import Connection
from uuid import UUID

from app.core.storage import query


def insert(db: Connection, key: UUID, title: str) -> None:
    query(db, "INSERT INTO tasks(id, title) VALUES (?, ?)", (str(key), title))


def find(db: Connection, key: UUID) -> str | None:
    rows = query(db, "SELECT title FROM tasks WHERE id = ?", (str(key),))
    return rows[0][0] if rows else None
