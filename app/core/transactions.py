"""Opt-in retries for a complete database-only operation."""

import asyncio
from collections.abc import Awaitable, Callable
from secrets import randbelow

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db import AppSession, engine
from app.core.logger import log


class _Attempt(AppSession):
    # The transaction context owns the only commit. A callback must not commit a partial result.
    async def commit(self) -> None:
        raise RuntimeError("retry_transaction owns the commit")

    async def rollback(self) -> None:
        raise RuntimeError("Raise an exception to abort retry_transaction")


async def retry_transaction[T](
    operation: Callable[[AsyncSession], Awaitable[T]], *, bind: AsyncEngine = engine, serializable: bool = False
) -> T:
    """Run database work in a fresh session per attempt. Publish only after this returns."""
    attempt = 1
    while True:
        try:
            async with _Attempt(bind, autoflush=False, expire_on_commit=False) as db, db.begin():
                if serializable:
                    await db.execute(text("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE"))
                return await operation(db)
        except DBAPIError as error:
            state = getattr(error.orig, "sqlstate", None)
            if state not in {"40001", "40P01"} or attempt >= 3:
                raise
            delay = 1 + randbelow(50 * 2 ** (attempt - 1))
            log.warning("db_transaction_retry", sqlstate=state, attempt=attempt, retry_delay_ms=delay)
            await asyncio.sleep(delay / 1000)
            attempt += 1
