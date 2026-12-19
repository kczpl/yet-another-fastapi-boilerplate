from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.core.dependencies import AsyncDb
from app.core.exceptions import raise_not_found
from app.core.pagination import CursorPagination, Pagination, encode_cursor
from app.core.responses import MESSAGES, APIResponse
from app.features.items.dependencies import LockedItem, ValidItem
from app.features.items.schemas import ItemCreate, ItemCursorResponse, ItemListResponse, ItemResponse, ItemUpdate
from app.features.items.services.create import CreateItemService
from app.features.items.services.delete import DeleteItemService
from app.features.items.services.list import ListItemsService, ScrollItemsService
from app.features.items.services.update import UpdateItemService

# No prefix on the router — use full paths in every decorator (keeps REST paths
# explicit and greppable). Aggregated under /api/v1 in app/api/__init__.py.
router = APIRouter(tags=["items"])


@router.post("/items", response_model=APIResponse[ItemResponse], status_code=status.HTTP_201_CREATED)
async def create_item(body: ItemCreate, db: AsyncDb) -> dict:
    item = await CreateItemService(db).call(name=body.name, description=body.description)
    return {"message": MESSAGES["created"], "data": item}


@router.get("/items", response_model=APIResponse[ItemListResponse])
async def list_items(
    db: AsyncDb,
    pagination: Annotated[Pagination, Query()],
) -> dict:
    return {"data": await ListItemsService(db).call(page=pagination.page, page_size=pagination.page_size)}


@router.get("/items/cursor", response_model=APIResponse[ItemCursorResponse])
async def scroll_items(db: AsyncDb, pagination: Annotated[CursorPagination, Query()]) -> dict:
    items, has_more = await ScrollItemsService(db).call(position=pagination.position, page_size=pagination.page_size)
    cursor = encode_cursor(items[-1].created_at, items[-1].id) if has_more else None
    return {"data": {"items": items, "has_more": has_more, "next_cursor": cursor}}


@router.get("/items/{item_id}", response_model=APIResponse[ItemResponse])
async def get_item(item: ValidItem) -> dict:
    # valid_item_id (dependency) already loaded the item or raised 404.
    return {"data": item}


@router.patch("/items/{item_id}", response_model=APIResponse[ItemResponse])
async def update_item(item_id: UUID, body: ItemUpdate, db: AsyncDb) -> dict:
    # model_dump() leaves out the MISSING fields, so only the sent fields change.
    item = await UpdateItemService(db).call(item_id, **body.model_dump())
    if item is None:
        raise_not_found("item_not_found")
    return {"data": item}


@router.delete("/items/{item_id}", response_model=APIResponse[None])
async def delete_item(item: LockedItem, db: AsyncDb) -> dict:
    await DeleteItemService(db).call(item)
    return {"message": MESSAGES["deleted"]}
