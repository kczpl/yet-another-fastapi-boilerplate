from uuid import UUID, uuid7

from app.core.storage import connection, transaction
from app.features.example import repository


def create(title: str) -> UUID:
    key = uuid7()
    with transaction() as db:
        repository.insert(db, key, title)
    return key


def get(key: UUID) -> str | None:
    with connection() as db:
        return repository.find(db, key)


def list_titles(limit: int) -> list[str]:
    with connection() as db:
        return repository.list_titles(db, limit)
