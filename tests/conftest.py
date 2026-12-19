import os
from collections.abc import AsyncGenerator, Iterator
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

# Must be set before importing app.core.extras (engine is built at import time).
os.environ["DATABASE_URL"] = (
    f"postgresql+psycopg://app_test:app_test@127.0.0.1:{os.environ.get('POSTGRES_TEST_PORT', '5433')}/app_test?connect_timeout=5"
)
os.environ["ENVIRONMENT"] = "development"
os.environ.update(
    POOL_SIZE="5",
    POOL_MAX_OVERFLOW="2",
    STATEMENT_TIMEOUT_MS="15000",
    LOCK_TIMEOUT_MS="2000",
    WORKER_STATEMENT_TIMEOUT_MS="60000",
    WORKER_LOCK_TIMEOUT_MS="5000",
    IDLE_IN_TRANSACTION_TIMEOUT="60",
)
# os.environ["SENTRY_DSN"] = ""
os.environ["CORS_ORIGINS"] = '["http://localhost:3000"]'
os.environ["RATE_LIMIT_PER_MINUTE"] = "0"  # tests/core/test_security.py enables it per test

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.db import AppSession, get_db
from app.main import api, app
from tests.factories.base import BaseFactory
from tests.transaction_guard import TransactionGuard

if find_spec("pydantic_ai") is not None:
    from pydantic_ai import models

    # A real model request fails in tests. TestModel and FunctionModel still work.
    models.ALLOW_MODEL_REQUESTS = False

TEST_DATABASE_URL = os.environ["DATABASE_URL"]
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _factory_classes(cls: type[BaseFactory] = BaseFactory) -> Iterator[type[BaseFactory]]:
    # Every BaseFactory subclass imported by the test modules (collection happens
    # before fixtures run, so all factories a test can use are already loaded).
    for subclass in cls.__subclasses__():
        yield subclass
        yield from _factory_classes(subclass)


@pytest.fixture(scope="session")
def migrated_db():
    command.upgrade(Config(str(PROJECT_ROOT / "alembic/alembic.ini")), "head")


@pytest_asyncio.fixture(scope="session")
async def engine(migrated_db) -> AsyncGenerator[AsyncEngine]:
    engine = create_async_engine(TEST_DATABASE_URL)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def transaction_guard() -> Iterator[TransactionGuard]:
    # A test that expects a finding clears transaction_guard.findings.
    guard = TransactionGuard()
    with guard.watching():
        yield guard
    if guard.findings:
        pytest.fail(guard.report(), pytrace=False)


@pytest_asyncio.fixture
async def db_session(engine: AsyncEngine) -> AsyncGenerator[AsyncSession]:
    # Each test runs inside a transaction that is rolled back afterwards, so tests
    # never see each other's writes.
    connection = await engine.connect()
    transaction = await connection.begin()
    session = async_sessionmaker(
        connection,
        class_=AppSession,
        expire_on_commit=False,
        autoflush=False,
        # The session works on its own SAVEPOINT instead of the fixture's transaction:
        # commit() -> RELEASE SAVEPOINT, rollback() -> ROLLBACK TO SAVEPOINT. Without this
        # the default ("conditional_savepoint") degrades to "rollback_only" here, so a
        # rollback in the code under test would kill the outer transaction and wipe the
        # test's data. Note: rollback() also discards uncommitted setup rows — commit the
        # setup (`await db_session.commit()`) when the code under test rolls back.
        join_transaction_mode="create_savepoint",
    )()
    for factory_cls in _factory_classes():
        factory_cls._meta.sqlalchemy_session = session

    yield session

    await session.close()
    await transaction.rollback()
    await connection.close()


@pytest_asyncio.fixture
async def probe_table(db_session: AsyncSession) -> None:
    await db_session.execute(
        text(
            "CREATE TEMP TABLE transaction_probe (id uuid PRIMARY KEY, name text NOT NULL CONSTRAINT probe_name CHECK (name <> ''))"
        )
    )
    # A test can roll back its own writes and still use the table.
    await db_session.commit()


@pytest.fixture(autouse=True)
def mock_celery():
    # Patch the broker boundary. Assert both the task arguments and the request header.
    if find_spec("celery") is None:
        yield None
        return

    from celery.app.task import Task

    with patch.object(Task, "apply_async") as mock_apply_async:
        yield mock_apply_async


@pytest.fixture(autouse=True)
def guard_enqueue(transaction_guard: TransactionGuard):
    # Each enqueue helper calls publisher.publish on the event loop. apply_async runs in a publisher thread,
    # where the stack of the caller is gone.
    if find_spec("celery") is None:
        yield
        return

    from app.workers import publisher

    delay = publisher.publish

    async def guarded_delay(*args, **kwargs) -> None:
        transaction_guard.enqueued()
        await delay(*args, **kwargs)

    with patch.object(publisher, "publish", guarded_delay):
        yield


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient]:
    async def override_get_db():
        yield db_session

    api.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac
    finally:
        api.dependency_overrides.clear()
