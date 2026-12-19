import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import engine, session_scope
from app.core.logger import log, setup_logging
from app.features.items import repository
from app.features.items.services.create import CreateItemService

DEMO_ITEMS = (
    ("Welcome", "A first example item."),
    ("Quarterly report", "Revenue grew in the third quarter. Costs stayed flat."),
    ("No description", None),
)


async def seed(db: AsyncSession) -> int:
    if not await repository.count_items(db):
        for name, description in DEMO_ITEMS:
            await CreateItemService(db).call(name=name, description=description)
        return len(DEMO_ITEMS)
    return 0


async def main() -> None:
    try:
        async with session_scope() as db:
            created = await seed(db)
    finally:
        await engine.dispose()
    log.info("seed_completed", created_rows=created)


if __name__ == "__main__":
    setup_logging(app="seed")
    asyncio.run(main())
