import os
import subprocess
import sys

import pytest

pytest.importorskip("celery")

from sqlalchemy import literal, select, text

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


def test_worker_imports_without_http_or_ai_settings():
    code = """
import sys
from app.workers.celery import celery
celery.loader.import_default_modules()
assert "fastapi" not in sys.modules
assert "pydantic_ai" not in sys.modules
assert "tasks.heartbeat_default" in celery.tasks
"""
    env = dict(os.environ, AI_REQUEST_TIMEOUT="unused", READY_TIMEOUT="unused")
    subprocess.run([sys.executable, "-c", code], check=True, env=env)  # noqa: S603 — fixed local import check


class LimitsService(Service):
    async def call(self):
        return (
            await self.db.scalar(text("SHOW application_name")),
            await self.db.scalar(text("SHOW statement_timeout")),
            await self.db.scalar(text("SHOW lock_timeout")),
        )


@pytest.mark.usefixtures("async_runner")
def test_worker_uses_its_own_query_and_lock_deadlines():
    assert run_service(LimitsService) == ("worker", "1min", "5s")
