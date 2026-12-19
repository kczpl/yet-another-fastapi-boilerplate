import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import perf_counter
from uuid import UUID

from kombu.exceptions import OperationalError
from structlog.contextvars import get_contextvars

from app.core.errors import PublishUnavailableError
from app.core.logger import log
from app.workers.base import BaseTask
from app.workers.celery import celery, celery_config

# demo:start
from app.workers.registry import summarize_item_task

# demo:end

# Public API to enqueue tasks from application code. Feature code awaits these helpers
# after the commit. Never call task.delay() / task.apply_async() outside app/workers/.
# When you add a task, add a typed async enqueue_<task_name> helper here.

# A publish is a blocking broker call. These threads keep a hung broker away from the
# event loop and from the default thread pool. broker_pool_limit caps the connections.
_publisher = ThreadPoolExecutor(max_workers=celery.conf.broker_pool_limit, thread_name_prefix="celery-publish")
_capacity = BoundedSemaphore(celery_config.PUBLISH_MAX_IN_FLIGHT)


def _task_fields(task: BaseTask) -> dict[str, str]:
    return {"task_name": str(task.name), "queue": getattr(task, "queue", None) or celery.conf.task_default_queue}


def _publish(task: BaseTask, args: tuple[object, ...]) -> None:
    start = perf_counter()
    request_id = get_contextvars().get("request_id")
    headers = {"request_id": request_id} if request_id else {}
    try:
        result = task.apply_async(args=args, headers=headers)
    except OperationalError as error:
        log.error(
            "celery_publish_failed",
            **_task_fields(task),
            error_type=type(error).__name__,
            publish_ms=round((perf_counter() - start) * 1000, 1),
        )
        raise PublishUnavailableError from error
    log.info(
        "celery_task_enqueued",
        task_id=result.id,
        **_task_fields(task),
        publish_ms=round((perf_counter() - start) * 1000, 1),
    )


async def _delay(task: BaseTask, *args: object) -> None:
    # A cancelled caller must not release a slot while the thread is still publishing.
    capacity = _capacity
    if not capacity.acquire(blocking=False):
        log.warning("celery_publish_rejected", **_task_fields(task))
        raise PublishUnavailableError
    try:
        future = _publisher.submit(contextvars.copy_context().run, _publish, task, args)
    except BaseException:
        capacity.release()
        raise
    future.add_done_callback(lambda _: capacity.release())
    await asyncio.wrap_future(future)


# demo:start
async def enqueue_summarize_item(item_id: UUID) -> None:
    await _delay(summarize_item_task, str(item_id))


# demo:end
