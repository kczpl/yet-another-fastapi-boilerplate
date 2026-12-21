import asyncio
from collections.abc import Coroutine
from typing import Any

from celery.exceptions import SoftTimeLimitExceeded
from celery.signals import worker_process_init, worker_process_shutdown
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import create_db_engine, engine, session_scope
from app.workers.celery import celery_config

_runner: asyncio.Runner | None = None
_worker_engine: AsyncEngine | None = None


def run_async[T](coro: Coroutine[Any, Any, T]) -> T:
    if _runner is None:
        coro.close()
        raise RuntimeError("async runner not initialized — is this running inside a Celery worker?")
    # Each prefork child runs one job at a time. create_task copies the current log context.
    loop = _runner.get_loop()
    try:
        job = loop.create_task(coro)
        return loop.run_until_complete(job)
    except SoftTimeLimitExceeded:
        # The signal can interrupt the loop while the coroutine waits for I/O.
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        raise


def run_service(service_cls: type, *args, **kwargs):
    # Opens a unit of work (commit on success / rollback on error), runs the
    # service on the worker's persistent event loop and returns its result.
    async def _run():
        async with session_scope(bind=_worker_engine) as db:
            return await service_cls(db).call(*args, **kwargs)

    return run_async(_run())


@worker_process_init.connect
def setup_async_runner(**kwargs):
    global _runner, _worker_engine
    _runner = asyncio.Runner()
    # Forked children inherit the parent's connection pool with stale file
    # descriptors — dispose the Postgres engine after fork.
    _runner.run(engine.dispose(close=False))
    _worker_engine = create_db_engine(
        "worker", celery_config.WORKER_STATEMENT_TIMEOUT_MS, celery_config.WORKER_LOCK_TIMEOUT_MS
    )


@worker_process_shutdown.connect
def cleanup_async_runner(**kwargs):
    global _runner, _worker_engine
    if _runner is None:
        return
    if _worker_engine is not None:
        _runner.run(_worker_engine.dispose())
        _worker_engine = None
    _runner.close()
    _runner = None
