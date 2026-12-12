import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from uuid import UUID

from structlog.contextvars import get_contextvars

from app.core.logger import log
from app.workers.base import BaseTask
from app.workers.celery import celery
from app.workers.registry import summarize_item_task

# Public API to enqueue tasks from application code. Feature code awaits these helpers
# after the commit. Never call task.delay() / task.apply_async() outside app/workers/.
# When you add a task, add a typed async enqueue_<task_name> helper here.

# A publish is a blocking broker call. These threads keep a hung broker away from the
# event loop and from the default thread pool. broker_pool_limit caps the connections.
_publisher = ThreadPoolExecutor(max_workers=celery.conf.broker_pool_limit, thread_name_prefix="celery-publish")


async def _delay(task: BaseTask, *args: object) -> None:
    # The copied context keeps the log and trace context of the caller in the publish.
    context = contextvars.copy_context()
    request_id = get_contextvars().get("request_id")
    headers = {"request_id": request_id} if request_id else {}
    publish = partial(context.run, task.apply_async, args=args, headers=headers)
    result = await asyncio.get_running_loop().run_in_executor(_publisher, publish)
    log.info("celery_task_enqueued", task_id=result.id, task_name=task.name)


async def enqueue_summarize_item(item_id: UUID) -> None:
    await _delay(summarize_item_task, str(item_id))
