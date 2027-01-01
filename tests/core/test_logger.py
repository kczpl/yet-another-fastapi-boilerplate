import json
import re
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

LOG_NESTED_ERRORS = """
from app.core.logger import log, setup_logging

def read():
    raise KeyError("private-value")

def wrap():
    try:
        read()
    except KeyError as exc:
        raise RuntimeError("private-value") from exc

setup_logging(colors=False)
try:
    try:
        wrap()
    except RuntimeError as exc:
        raise ExceptionGroup("private-value", [exc]) from None
except ExceptionGroup as exc:
    log.error("unhandled_exception", exc_info=exc)
"""


def _run(source: str) -> list[dict]:
    result = subprocess.run(  # noqa: S603 — fixed test source and the current interpreter
        [sys.executable, "-c", source], capture_output=True, check=True, text=True
    )
    assert "private-value" not in result.stderr
    return [json.loads(line) for line in result.stderr.splitlines()]


def test_error_logs_keep_frames_without_exception_values():
    events = _run(LOG_ERRORS)
    assert [entry["event"] for entry in events] == ["unhandled_exception", "celery_task_trace"]
    for event in events:
        assert "ValueError" in event["exception"]
        assert "<string>:" in event["exception"]


def test_error_logs_show_the_cause_and_the_members_of_a_group():
    [event] = _run(LOG_NESTED_ERRORS)
    lines = [re.sub(r"<string>:\d+ ", "", line) for line in event["exception"].splitlines()]
    assert lines == [
        "ExceptionGroup",
        "in <module>",
        "Contains:",
        "RuntimeError",
        "in <module>",
        "in wrap",
        "Caused by:",
        "KeyError",
        "in wrap",
        "in read",
    ]


def test_release_fields_in_application_and_library_logs(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("VERSION", "rev-123")
    events = _run(LOG_ERRORS)
    assert [(e["app"], e["env"], e["version"]) for e in events] == [("api", "staging", "rev-123")] * 2
