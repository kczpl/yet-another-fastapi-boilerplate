from collections.abc import Callable
from typing import Any, cast

from app.workers.base import BaseTask
from app.workers.celery import celery, celery_config
from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY

_queues: dict[str, str] = {}


# Celery 6 ignores a queue on the task itself. The router finds the queue by the task name.
def _route(name: str, *_: object, **__: object) -> str | None:
    return _queues.get(name)


# Use update(). An assignment does not replace the routes that an earlier publish cached.
celery.conf.update(task_routes=(_route,))


def celery_task(
    *, name: str, soft_time_limit: int, time_limit: int, queue: str = QUEUE_DEFAULT, **options: Any
) -> Callable[[Callable[..., Any]], BaseTask]:
    if not 0 < soft_time_limit < time_limit < celery_config.BROKER_VISIBILITY_TIMEOUT:
        raise ValueError(f"{name}: require 0 < soft_time_limit < time_limit < BROKER_VISIBILITY_TIMEOUT")
    _queues[name] = queue
    options.update(name=name, soft_time_limit=soft_time_limit, time_limit=time_limit)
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
