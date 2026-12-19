import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import API_V1_PREFIX, api_v1_router
from app.core.db import engine
from app.core.dependencies import AsyncDb, api_config
from app.core.errors import PublishUnavailableError
from app.core.exceptions import error_response
from app.core.http import create_api
from app.core.logger import log, setup_logging
from app.core.responses import ERROR_RESPONSES
from app.core.security import setup_security_middleware

# from app.integrations.sentry.client import init_sentry

setup_logging()
# init_sentry()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # uvicorn applies its own dictConfig after import time, clobbering our handlers —
    # re-run here to restore the unified format for uvicorn's own loggers.
    setup_logging()
    try:
        yield
    finally:
        await engine.dispose()


api = create_api(lifespan)


@api.exception_handler(PublishUnavailableError)
async def publish_error(request: Request, exc: PublishUnavailableError) -> Response:
    return error_response(503, "publish_unavailable", {})


@api.get("/ready", include_in_schema=False)
async def ready(db: AsyncDb) -> Response:
    # Readiness probe: a load balancer sends no requests to a process without the database.
    try:
        async with asyncio.timeout(api_config.READY_TIMEOUT):
            await db.execute(text("SELECT 1"))
    except (TimeoutError, SQLAlchemyError) as error:
        log.warning("readiness_check_failed", error_type=type(error).__name__)
        return Response(content="Unavailable", status_code=503, media_type="text/plain")
    return Response(content="OK", media_type="text/plain")


# Match the probes first. A prefix on the include also skips a second build of nested routes.
api.include_router(api_v1_router, prefix=API_V1_PREFIX, responses=ERROR_RESPONSES)
app = setup_security_middleware(api)
