import uuid
from datetime import datetime
from typing import TypedDict, Unpack

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.items.models import Item

# Repository functions never commit — they flush to materialize IDs/defaults. The
# transaction belongs to the caller (route service commits; Celery auto-commits).


class ItemChanges(TypedDict, total=False):
    name: str
    description: str | None
    summary: str | None


async def create_item(db: AsyncSession, *, name: str, description: str | None = None) -> Item:
    item = Item(name=name, description=description)
    db.add(item)
    await db.flush()
    return item


async def get_item_by_id(db: AsyncSession, item_id: uuid.UUID) -> Item | None:
    result = await db.execute(select(Item).where(Item.id == item_id))
    return result.scalar_one_or_none()


async def get_item_for_update(db: AsyncSession, item_id: uuid.UUID) -> Item | None:
    # The row lock makes concurrent writers wait until this transaction ends.
    # populate_existing replaces the stale attributes of an item that the session holds.
    stmt = select(Item).where(Item.id == item_id).with_for_update().execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_items_with_count(
    db: AsyncSession,
    *,
    limit: int,
    offset: int,
) -> tuple[list[Item], int]:
    # A separate count also works when the requested page is past the last row.
    total = await count_items(db)
    if offset >= total:
        return [], total
    stmt = select(Item).order_by(Item.created_at.desc(), Item.id.desc()).limit(limit).offset(offset)
    items = await db.scalars(stmt)
    return list(items), total


async def list_items_after(db: AsyncSession, *, position: tuple[datetime, uuid.UUID] | None, limit: int) -> list[Item]:
    stmt = select(Item).order_by(Item.created_at.desc(), Item.id.desc()).limit(limit)
    if position is not None:
        stmt = stmt.where(tuple_(Item.created_at, Item.id) < position)
    return list(await db.scalars(stmt))


async def count_items(db: AsyncSession) -> int:
    return (await db.scalar(select(func.count()).select_from(Item))) or 0


async def set_item_summary(db: AsyncSession, item_id: uuid.UUID, description: str, summary: str) -> bool:
    # One writer can store a summary, and only for the input it read.
    statement = (
        update(Item)
        .where(Item.id == item_id, Item.description == description, Item.summary.is_(None))
        .values(summary=summary)
        .returning(Item.id)
    )
    return await db.scalar(statement) is not None


async def update_item(db: AsyncSession, item: Item, **changes: Unpack[ItemChanges]) -> Item:
    for field, value in changes.items():
        setattr(item, field, value)
    await db.flush()
    return item


async def delete_item(db: AsyncSession, item: Item) -> None:
    await db.delete(item)
    await db.flush()
