from fastapi import FastAPI, Response
from starlette.types import Lifespan

from app.core.dependencies import api_config
from app.core.exceptions import setup_exception_handlers


def create_api(lifespan: Lifespan[FastAPI]) -> FastAPI:
    api = FastAPI(
        title="app",
        version=api_config.VERSION,
        docs_url="/docs" if api_config.SHOW_DOCS else None,
        redoc_url="/redoc" if api_config.SHOW_DOCS else None,
        openapi_url="/openapi.json" if api_config.SHOW_DOCS else None,
        lifespan=lifespan,
    )

    setup_exception_handlers(api)

    @api.get("/up", include_in_schema=False)
    async def up() -> Response:
        # Liveness probe — cheap on purpose (no DB round-trip); skipped by request logging.
        return Response(content="OK", media_type="text/plain")

    return api
