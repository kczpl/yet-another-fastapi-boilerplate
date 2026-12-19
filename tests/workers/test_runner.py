import subprocess
import sys

import pytest

pytest.importorskip("celery")

from sqlalchemy import literal, select

from app.services.base import Service
from app.workers.runner import cleanup_async_runner, run_async, run_service, setup_async_runner


class EchoService(Service):
    async def call(self, value: int) -> int | None:
        return await self.db.scalar(select(literal(value)))


@pytest.fixture
def async_runner():
    # The same signal handlers that a worker process calls after fork and at shutdown.
    setup_async_runner()
    yield
    cleanup_async_runner()


@pytest.mark.usefixtures("async_runner")
def test_run_service_returns_the_service_result():
    assert run_service(EchoService, 42) == 42


def test_run_async_without_runner_fails():
    async def noop() -> None:
        return None

    with pytest.raises(RuntimeError, match="async runner not initialized"):
        run_async(noop())


@pytest.mark.skipif(sys.platform != "linux", reason="Linux prefork workers only")
def test_replacing_a_pool_child_does_not_freeze_runtime_cycles():
    # Keep the process-wide GC state of the test runner intact.
    code = """
import gc
import sys
import weakref
from celery.signals import worker_before_create_process
from app.workers.celery import celery

celery.loader.import_default_modules()
assert "fastapi" not in sys.modules
assert gc.get_freeze_count() == 0
worker_before_create_process.send(sender=None)
assert gc.get_freeze_count() > 0
assert gc.isenabled()

class Job:
    pass

job = Job()
job.loop = job
ref = weakref.ref(job)
worker_before_create_process.send(sender=None)
del job
gc.collect()
assert ref() is None
"""
    result = subprocess.run(  # noqa: S603 — fixed source and the current interpreter
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
