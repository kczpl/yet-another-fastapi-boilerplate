import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from app.api import API_V1_PREFIX, api_v1_router
from app.core.exceptions import error_response, handle_generic_exception
from app.core.http import create_api
from app.core.logger import log, setup_logging
from app.core.responses import ERROR_RESPONSES
from app.core.security import setup_security_middleware
from app.core.storage import connection

# from app.integrations.sentry.client import init_sentry

setup_logging()
# init_sentry()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # uvicorn applies its own dictConfig after import time, clobbering our handlers —
    # re-run here to restore the unified format for uvicorn's own loggers.
    setup_logging()
    yield


api = create_api(lifespan)


@api.exception_handler(sqlite3.OperationalError)
async def sqlite_failure(request: Request, exc: sqlite3.OperationalError) -> Response:
    if getattr(exc, "sqlite_errorcode", 0) & 255 in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
        return error_response(503, "storage_busy", {}, headers={"Retry-After": "1"})
    return await handle_generic_exception(request, exc)


@api.get("/ready", include_in_schema=False)
def ready() -> Response:
    try:
        with connection() as db:
            db.execute("SELECT name FROM schema_migrations LIMIT 1")
    except sqlite3.Error as error:
        log.warning("readiness_check_failed", error_type=type(error).__name__)
        return Response(content="Unavailable", status_code=503, media_type="text/plain")
    return Response(content="OK", media_type="text/plain")


# Match the probes first. A prefix on the include also skips a second build of nested routes.
api.include_router(api_v1_router, prefix=API_V1_PREFIX, responses=ERROR_RESPONSES)
app = setup_security_middleware(api)
