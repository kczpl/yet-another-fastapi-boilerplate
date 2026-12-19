from typing import Unpack
from uuid import UUID

from app.features.items import repository
from app.features.items.models import Item
from app.features.items.repository import ItemChanges
from app.services.base import Service


class UpdateItemService(Service):
    async def call(self, item_id: UUID, **changes: Unpack[ItemChanges]) -> Item | None:
        # Lock only after the caller validates the whole request.
        item = await repository.get_item_for_update(self.db, item_id)
        if item is None:
            return None
        # A new description makes the old summary stale.
        if changes.get("description", item.description) != item.description:
            changes["summary"] = None
        await repository.update_item(self.db, item, **changes)
        await self.db.commit()
        return item
