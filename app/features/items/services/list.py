import math
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.features.items import repository
from app.features.items.models import Item
from app.services.base import Service


class ItemPage(TypedDict):
    items: list[Item]
    page: int
    page_size: int
    total_count: int
    total_pages: int


class ListItemsService(Service):
    async def call(self, *, page: int, page_size: int) -> ItemPage:
        items, total_count = await repository.list_items_with_count(
            self.db,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        return {
            "items": items,
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": math.ceil(total_count / page_size),
        }


class ScrollItemsService(Service):
    async def call(self, *, position: tuple[datetime, UUID] | None, page_size: int) -> tuple[list[Item], bool]:
        rows = await repository.list_items_after(self.db, position=position, limit=page_size + 1)
        return rows[:page_size], len(rows) > page_size
