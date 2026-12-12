import logging
import sys
import traceback

import structlog
from structlog.dev import ConsoleRenderer
from structlog.typing import ExcInfo

from app.core.config import api_config


def _traceback(exc_info: ExcInfo) -> str:
    # An exception message can contain user input or the values of a failed SQL statement.
    error, _, trace = exc_info
    frames = [f"{frame.filename}:{frame.lineno} in {frame.name}" for frame in traceback.extract_tb(trace)]
    return "\n".join([error.__name__, *frames])


def _safe_task_log(_logger, _name, event_dict):
    # Celery includes the task result or the exception text in its own trace messages.
    if event_dict["_record"].name == "celery.app.trace":
        event_dict["event"] = "celery_task_trace"
    return event_dict


def setup_logging(log_level: str | None = None, colors: bool | None = None, app: str = "api") -> None:
    if log_level is None:
        log_level = api_config.LOG_LEVEL
    if colors is None:
        colors = api_config.is_development and sys.stderr.isatty()

    def _add_app(_logger, _name, event_dict):
        event_dict.setdefault("app", app)
        return event_dict

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        _add_app,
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
