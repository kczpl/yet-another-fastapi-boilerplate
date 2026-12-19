from collections.abc import Callable
from typing import Any, cast

from app.workers.base import BaseTask
from app.workers.celery import celery, celery_config
from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY


def celery_task(*, soft_time_limit: int, time_limit: int, **options: Any) -> Callable[[Callable[..., Any]], BaseTask]:
    if not 0 < soft_time_limit < time_limit < celery_config.BROKER_VISIBILITY_TIMEOUT:
        raise ValueError(f"{options.get('name')}: require 0 < soft_time_limit < time_limit < BROKER_VISIBILITY_TIMEOUT")
    options.update(soft_time_limit=soft_time_limit, time_limit=time_limit)
    # celery.task has no type hints. The cast gives each task the BaseTask type for enqueue.py.
    return cast(Callable[[Callable[..., Any]], BaseTask], celery.task(**options))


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
