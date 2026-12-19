from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from app.api import API_V1_PREFIX, api_v1_router
from app.core.http import create_api
from app.core.logger import setup_logging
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
    yield


api = create_api(lifespan)


@api.get("/ready", include_in_schema=False)
async def ready() -> Response:
    return Response(content="OK", media_type="text/plain")


# Match the probes first. A prefix on the include also skips a second build of nested routes.
api.include_router(api_v1_router, prefix=API_V1_PREFIX, responses=ERROR_RESPONSES)
app = setup_security_middleware(api)
