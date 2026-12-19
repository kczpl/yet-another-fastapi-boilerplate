import os
from collections.abc import AsyncGenerator

os.environ["ENVIRONMENT"] = "development"
# os.environ["SENTRY_DSN"] = ""
os.environ["CORS_ORIGINS"] = '["http://localhost:3000"]'
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.storage import storage
from app.main import app
from scripts.storage import migrate


@pytest.fixture(autouse=True)
def isolated_path(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "SQLITE_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(storage, "SQLITE_BUSY_MS", 40)


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient]:
    migrate()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
