import logging
import sys
import traceback

import structlog
from structlog.dev import ConsoleRenderer
from structlog.typing import ExcInfo

from app.core.config import settings


def _traceback(exc_info: ExcInfo) -> str:
    # An exception message can contain user input or the values of a failed SQL statement.
    return "\n".join(_error_lines(traceback.TracebackException(*exc_info, lookup_lines=False)))


def _error_lines(error: traceback.TracebackException) -> list[str]:
    lines = [error.exc_type_str, *(f"{frame.filename}:{frame.lineno} in {frame.name}" for frame in error.stack)]
    context = None if error.__suppress_context__ else error.__context__
    if cause := error.__cause__ or context:
        lines += ["Caused by:", *_error_lines(cause)]
    for member in error.exceptions or []:
        lines += ["Contains:", *_error_lines(member)]
    return lines


def _safe_task_log(_logger, _name, event_dict):
    # Celery includes the task result or the exception text in its own trace messages.
    if event_dict["_record"].name == "celery.app.trace":
        event_dict["event"] = "celery_task_trace"
    return event_dict


def setup_logging(log_level: str | None = None, colors: bool | None = None, app: str = "api") -> None:
    if log_level is None:
        log_level = settings.LOG_LEVEL
    if colors is None:
        colors = settings.is_development and sys.stderr.isatty()

    def _add_release(_logger, _name, event_dict):
        event_dict.setdefault("app", app)
        event_dict["env"] = settings.ENVIRONMENT
        event_dict["version"] = settings.VERSION
        return event_dict

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        _add_release,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.ExceptionRenderer(_traceback),
    ]

    renderer = ConsoleRenderer(colors=True) if colors else structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=[_safe_task_log, *shared_processors],
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
        )
    )

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(log_level.upper())

    # quiet noisy third-party loggers
    for name in ("httpx", "boto3", "botocore", "urllib3", "uvicorn.access", "celery.app.trace"):
        logging.getLogger(name).setLevel(logging.WARNING)

    # uvicorn re-applies its own dictConfig on boot — strip its handlers and force
    # propagation so its logs flow through our root handler in our format.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True


log = structlog.get_logger()

bind_context = structlog.contextvars.bind_contextvars
clear_context = structlog.contextvars.clear_contextvars
