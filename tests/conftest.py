import os
from collections.abc import AsyncGenerator

os.environ["ENVIRONMENT"] = "development"
# os.environ["SENTRY_DSN"] = ""
os.environ["CORS_ORIGINS"] = '["http://localhost:3000"]'
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
