from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from time import perf_counter

from sqlalchemy import MetaData, event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction, SessionTransactionOrigin
from sqlalchemy.pool import AsyncAdaptedQueuePool, PoolProxiedConnection

from app.core.extras import database_config
from app.core.stats import query_stats

# PostgreSQL naming convention for constraints and indexes — applied by SQLAlchemy
# MetaData and by Alembic ops (env.py passes target_metadata). The names it
# produces are listed in .agents/rules/backend/database.md.
NAMING_CONVENTION = {
    "ix": "%(table_name)s_%(column_0_N_name)s_idx",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
    "ck": "%(table_name)s_%(constraint_name)s_check",
    "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
    "pk": "%(table_name)s_pkey",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def to_psycopg_url(url: str) -> str:
    # Normalize any common Postgres URL flavor onto the async psycopg3 driver.
    for prefix in ("postgresql://", "postgresql+asyncpg://"):
        if url.startswith(prefix):
            return url.replace(prefix, "postgresql+psycopg://", 1)
    return url


def connect_args(
    application_name: str, *, idle_seconds: int = 0, statement_ms: int = 0, lock_ms: int = 0
) -> dict[str, str | int]:
    # Omit disabled settings so deployments can set them on the PostgreSQL role.
    limits = {
        "idle_in_transaction_session_timeout": idle_seconds * 1000,
        "statement_timeout": statement_ms,
        "lock_timeout": lock_ms,
    }
    options = " ".join(f"-c {name}={value}" for name, value in limits.items() if value)
    args: dict[str, str | int] = {
        "application_name": application_name,
        "connect_timeout": database_config.CONNECT_TIMEOUT,
    }
    if options:
        previous = make_url(database_config.DATABASE_URL).query.get("options", "")
        args["options"] = f"{previous} {options}".strip()
    return args


class _TimedPool(AsyncAdaptedQueuePool):
    def connect(self) -> PoolProxiedConnection:
        # Measure the full checkout, including connect, pre-ping and failed attempts.
        stats = query_stats.get()
        if stats is None:
            return super().connect()
        start = perf_counter()
        try:
            return super().connect()
        finally:
            stats.pool_seconds += perf_counter() - start


def _start_query(conn, cursor, statement, parameters, context, executemany) -> None:
    if stats := query_stats.get():
        stats.count += 1
        context.query_start = perf_counter()


def _finish_query(conn, cursor, statement, parameters, context, executemany) -> None:
    _record_query(context)


def _record_query(context) -> None:
    start = getattr(context, "query_start", None)
    if start is not None and (stats := query_stats.get()):
        context.query_start = None
        elapsed = perf_counter() - start
        stats.seconds += elapsed
        stats.slowest = max(stats.slowest, elapsed)


def create_db_engine(application_name: str, statement_ms: int, lock_ms: int) -> AsyncEngine:
    db = create_async_engine(
        to_psycopg_url(database_config.DATABASE_URL),
        hide_parameters=True,
        poolclass=_TimedPool,
        pool_pre_ping=True,
        pool_size=database_config.POOL_SIZE,
        max_overflow=database_config.POOL_MAX_OVERFLOW,
        pool_timeout=database_config.POOL_TIMEOUT,
        pool_recycle=database_config.POOL_RECYCLE,
        connect_args=connect_args(
            application_name,
            idle_seconds=database_config.IDLE_IN_TRANSACTION_TIMEOUT,
            statement_ms=statement_ms,
            lock_ms=lock_ms,
        ),
    )
    event.listen(db.sync_engine, "before_cursor_execute", _start_query)
    event.listen(db.sync_engine, "after_cursor_execute", _finish_query)
    event.listen(db.sync_engine, "handle_error", lambda error: _record_query(error.execution_context))
    return db


engine = create_db_engine("api", database_config.STATEMENT_TIMEOUT_MS, database_config.LOCK_TIMEOUT_MS)


_ON_COMMIT = "on_commit"


class _AppSyncSession(Session):
    pass


# Each other end of the transaction drops the callbacks: rollback, close, reset or a begin() block.
@event.listens_for(_AppSyncSession, "after_transaction_end")
def _drop_callbacks(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(_ON_COMMIT, None)


# The callbacks of on_commit() run in order after a successful commit. A failed callback raises
# and skips the callbacks after it. The commit stays.
class AppSession(AsyncSession):
    sync_session_class = _AppSyncSession

    async def commit(self) -> None:
        # Take the callbacks first: the end of the transaction drops them, also a failed commit.
        callbacks = self.info.pop(_ON_COMMIT, [])
        await super().commit()
        for callback in callbacks:
            await callback()


# Send a task, an email or an event only for data that the commit stored. The arguments bind now.
def on_commit[**P](
    db: AsyncSession, callback: Callable[P, Awaitable[object]], /, *args: P.args, **kwargs: P.kwargs
) -> None:
    if not isinstance(db, AppSession):
        raise TypeError("on_commit() needs an AppSession")
    # Without a transaction no commit follows: send it now. A write opens the transaction.
    transaction = db.sync_session.get_transaction()
    if transaction is None:
        raise RuntimeError("on_commit() needs an open transaction")
    # A savepoint rollback does not drop the callback, and the end of a begin() block does not run it.
    if db.in_nested_transaction() or transaction.origin is not SessionTransactionOrigin.AUTOBEGIN:
        raise RuntimeError("Call on_commit() outside begin() and begin_nested(), then await db.commit()")
    db.info.setdefault(_ON_COMMIT, []).append(partial(callback, *args, **kwargs))


SessionLocal = async_sessionmaker(engine, class_=AppSession, autoflush=False, expire_on_commit=False)


# FastAPI dependency — the request owns the transaction and commits explicitly
# (route-facing services call `await self.db.commit()`); closing the session
# rolls back anything left uncommitted.
async def get_db() -> AsyncGenerator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


# Unit of work for Celery tasks — commits on success, rolls back on error.
@asynccontextmanager
async def session_scope(*, bind: AsyncEngine | None = None) -> AsyncGenerator[AsyncSession]:
    session = SessionLocal(bind=bind) if bind is not None else SessionLocal()
    async with session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
