from uuid import UUID

from app.core.logger import bind_context
from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY
from app.workers.runner import run_service
from app.workers.tasks import celery_task, heartbeat_default_task, heartbeat_heavy_task

__all__ = [
    "celery_task",
    "example_cleanup_task",
    "heartbeat_default_task",
    "heartbeat_heavy_task",
    "summarize_item_task",
]


@celery_task(
    name="tasks.summarize_item",
    queue=QUEUE_HEAVY,
    max_retries=0,
    time_limit=300,
    soft_time_limit=240,
)
def summarize_item_task(item_id: str) -> dict:
    from app.features.items.services.summarize import SummarizeItemService

    bind_context(item_id=item_id)
    # JSON task arguments carry the id as str. Parse it here, at the task boundary.
    return run_service(SummarizeItemService, UUID(item_id))


@celery_task(
    name="tasks.example_cleanup",
    queue=QUEUE_DEFAULT,
    max_retries=0,
    time_limit=300,
    soft_time_limit=240,
)
def example_cleanup_task() -> dict:
    # This example has no schedule. Add an entry to beat_schedule when needed.
    from app.features.items.services.cleanup import CleanupItemsService

    return run_service(CleanupItemsService)
