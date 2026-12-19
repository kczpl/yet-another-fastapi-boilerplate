from uuid import UUID

from app.workers import publisher
from app.workers.registry import summarize_item_task


async def enqueue_summarize_item(item_id: UUID) -> None:
    await publisher.publish(summarize_item_task, str(item_id))
