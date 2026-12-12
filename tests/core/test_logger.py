import json
import subprocess
import sys

# Configure logging in a fresh process. Alembic and pytest also set root handlers.
LOG_ERRORS = """
import logging

from app.core.logger import log, setup_logging

setup_logging(colors=False)
try:
    raise ValueError("private-value")
except ValueError as exc:
    log.error("unhandled_exception", exc_info=exc)
    logging.getLogger("celery.app.trace").exception("Task failed with %s", exc)
"""


def test_error_logs_keep_frames_without_exception_values():
    result = subprocess.run(  # noqa: S603 — fixed test source and the current interpreter
        [sys.executable, "-c", LOG_ERRORS], capture_output=True, check=True, text=True
    )
    assert "private-value" not in result.stderr
    events = [json.loads(line) for line in result.stderr.splitlines()]
    assert [entry["event"] for entry in events] == ["unhandled_exception", "celery_task_trace"]
    for event in events:
        assert "ValueError" in event["exception"]
        assert "<string>:" in event["exception"]
