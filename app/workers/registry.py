from collections.abc import Callable
from typing import Any, cast
from uuid import UUID

from app.core.logger import bind_context
from app.workers.base import BaseTask
from app.workers.celery import celery, celery_config
from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY
from app.workers.runner import run_service

# Service classes are imported INSIDE task bodies, not at module level. This is the
# one sanctioned deferred-import location: feature services import app/workers/enqueue.py
# at the top, enqueue.py imports this module for the task objects, so a module-level
# service import here would close the features -> queue -> registry -> features cycle.


def celery_task(*, soft_time_limit: int, time_limit: int, **options: Any) -> Callable[[Callable[..., Any]], BaseTask]:
    if not 0 < soft_time_limit < time_limit < celery_config.BROKER_VISIBILITY_TIMEOUT:
        raise ValueError(f"{options.get('name')}: require 0 < soft_time_limit < time_limit < BROKER_VISIBILITY_TIMEOUT")
    options.update(soft_time_limit=soft_time_limit, time_limit=time_limit)
    # celery.task has no type hints. The cast gives each task the BaseTask type for enqueue.py.
    return cast(Callable[[Callable[..., Any]], BaseTask], celery.task(**options))


# demo:start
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


# demo:end


# Liveness probes — one per worker queue. Bodies are pure on purpose (no DB/Redis)
# so the probe tests only "is this worker pulling and running tasks".
@celery_task(
    name="tasks.heartbeat_default",
    queue=QUEUE_DEFAULT,
    max_retries=0,
    time_limit=30,
    soft_time_limit=20,
)
def heartbeat_default_task() -> dict:
    return {"queue": QUEUE_DEFAULT}


@celery_task(
    name="tasks.heartbeat_heavy",
    queue=QUEUE_HEAVY,
    max_retries=0,
    time_limit=30,
    soft_time_limit=20,
)
def heartbeat_heavy_task() -> dict:
    return {"queue": QUEUE_HEAVY}
