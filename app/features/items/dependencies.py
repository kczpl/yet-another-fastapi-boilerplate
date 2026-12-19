from typing import Annotated
from uuid import UUID

from fastapi import Depends

from app.core.dependencies import AsyncDb
from app.core.exceptions import raise_not_found
from app.features.items import repository
from app.features.items.models import Item


def _require_item(item: Item | None) -> Item:
    if item is None:
        raise_not_found("item_not_found")
    return item


async def valid_item_id(item_id: UUID, db: AsyncDb) -> Item:
    return _require_item(await repository.get_item_by_id(db, item_id))


async def locked_item_id(item_id: UUID, db: AsyncDb) -> Item:
    return _require_item(await repository.get_item_for_update(db, item_id))


ValidItem = Annotated[Item, Depends(valid_item_id)]
LockedItem = Annotated[Item, Depends(locked_item_id)]
