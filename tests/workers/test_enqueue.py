import pytest

pytest.importorskip("celery")

import threading

from structlog.contextvars import get_contextvars, merge_contextvars
from structlog.testing import capture_logs

from app.core.logger import bind_context, clear_context
from app.workers.enqueue import _delay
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
            await _delay(heartbeat_default_task)
    finally:
        clear_context()

    mock_celery.assert_called_once_with(args=(), headers={"request_id": "req-1"})
    assert [(entry["event"], entry["request_id"], entry["task_id"]) for entry in logs] == [
        ("celery_task_enqueued", "req-1", "published")
    ]
    thread_name, request_id = seen[0]
    assert thread_name.startswith("celery-publish")
    assert request_id == "req-1"


def test_worker_correlates_only_the_originating_request():
    with capture_logs(processors=[merge_contextvars]) as logs:
        heartbeat_default_task.apply(task_id="from-api", headers={"request_id": "req-1"}, throw=True)
        heartbeat_default_task.apply(task_id="from-cron", throw=True)

    assert [(entry["task_id"], entry.get("request_id")) for entry in logs] == [
        ("from-api", "req-1"),
        ("from-cron", None),
    ]
    assert all(entry["duration_ms"] >= 0 for entry in logs)
    assert not get_contextvars()
