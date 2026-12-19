import pytest

pytest.importorskip("celery")

import asyncio
import threading

from kombu.exceptions import OperationalError
from structlog.contextvars import get_contextvars, merge_contextvars
from structlog.testing import capture_logs

from app.core.errors import PublishUnavailableError
from app.core.logger import bind_context, clear_context
from app.workers import publisher
from app.workers.registry import heartbeat_default_task


async def test_enqueue_publishes_in_a_publisher_thread_with_the_caller_context(mock_celery):
    # A publish on the event loop thread stops every request while the broker hangs.
    seen = []

    def publish(*args, **kwargs):
        seen.append((threading.current_thread().name, get_contextvars().get("request_id")))
        return mock_celery.return_value

    mock_celery.side_effect = publish
    mock_celery.return_value.id = "published"
    # The heartbeat task is part of the infrastructure, so the test needs no feature task.
    bind_context(request_id="req-1", user_id="local-only")
    try:
        with capture_logs(processors=[merge_contextvars]) as logs:
            await publisher.publish(heartbeat_default_task)
    finally:
        clear_context()

    mock_celery.assert_called_once_with(args=(), headers={"request_id": "req-1"})
    assert [(entry["event"], entry["request_id"], entry["task_id"]) for entry in logs] == [
        ("celery_task_enqueued", "req-1", "published")
    ]
    assert logs[0]["publish_ms"] >= 0
    assert logs[0]["queue"] == "default"
    thread_name, request_id = seen[0]
    assert thread_name.startswith("celery-publish")
    assert request_id == "req-1"


def test_worker_correlates_only_the_originating_request():
    with capture_logs(processors=[merge_contextvars]) as logs:
        heartbeat_default_task.apply(task_id="from-api", headers={"request_id": "req-1"}, throw=True)
        heartbeat_default_task.apply(task_id="from-cron", throw=True)

    started = [entry for entry in logs if entry["event"] == "celery_task_started"]
    completed = [entry for entry in logs if entry["event"] == "celery_task_completed"]
    assert [entry["task_id"] for entry in started] == ["from-api", "from-cron"]
    assert [(entry["task_id"], entry.get("request_id")) for entry in completed] == [
        ("from-api", "req-1"),
        ("from-cron", None),
    ]
    assert all(entry["duration_ms"] >= 0 for entry in completed)
    assert all(entry["retry_count"] == 0 and entry["db_queries"] == 0 for entry in completed)
    assert not get_contextvars()


async def test_cancelled_publisher_keeps_its_slot_until_thread_finishes(mock_celery, monkeypatch):
    running = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    capacity = threading.BoundedSemaphore(1)
    monkeypatch.setattr(publisher, "_capacity", capacity)

    def publish(**kwargs):
        loop.call_soon_threadsafe(running.set)
        assert release.wait(timeout=5)
        return mock_celery.return_value

    mock_celery.side_effect = publish
    job = asyncio.create_task(publisher.publish(heartbeat_default_task))
    try:
        await asyncio.wait_for(running.wait(), timeout=3)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        with pytest.raises(PublishUnavailableError):
            await publisher.publish(heartbeat_default_task)
        mock_celery.assert_called_once()
    finally:
        release.set()
        assert await asyncio.to_thread(capacity.acquire, timeout=3)


async def test_publish_failure_frees_capacity_and_hides_broker_error(mock_celery, monkeypatch):
    monkeypatch.setattr(publisher, "_capacity", threading.BoundedSemaphore(1))
    mock_celery.side_effect = OperationalError("private-value")
    with capture_logs() as logs, pytest.raises(PublishUnavailableError):
        await publisher.publish(heartbeat_default_task)
    assert logs[0]["event"] == "celery_publish_failed"
    assert "private-value" not in str(logs)
    mock_celery.side_effect = None
    await publisher.publish(heartbeat_default_task)
