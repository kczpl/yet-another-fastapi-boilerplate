"""Small executable example of tenant isolation, conditional writes and safe replay."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db import session_scope


class SoldOutError(Exception):
    pass


@pytest.fixture
async def inventory(engine: AsyncEngine):
    async with engine.begin() as conn:
        await conn.exec_driver_sql("""
            CREATE TABLE tx_inventory (
                tenant_id int NOT NULL, sku int NOT NULL, stock int NOT NULL CHECK (stock >= 0),
                sold int NOT NULL DEFAULT 0, PRIMARY KEY (tenant_id, sku))
        """)
        await conn.exec_driver_sql("""
            CREATE TABLE tx_reservations (
                id uuid PRIMARY KEY DEFAULT uuidv7(), tenant_id int NOT NULL, sku int NOT NULL,
                request_key text NOT NULL, UNIQUE (tenant_id, request_key),
                CONSTRAINT tx_reservations_id_version_check CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
                FOREIGN KEY (tenant_id, sku) REFERENCES tx_inventory (tenant_id, sku) ON DELETE RESTRICT)
        """)
        await conn.exec_driver_sql("CREATE INDEX tx_reservations_tenant_id_sku_idx ON tx_reservations (tenant_id, sku)")
        await conn.exec_driver_sql("INSERT INTO tx_inventory (tenant_id, sku, stock) VALUES (1, 42, 1), (1, 43, 2)")
    try:
        yield
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE tx_reservations, tx_inventory"))


async def _reserve(db: AsyncSession, tenant: int, key: str, sku: int) -> UUID:
    # The table scopes the operation. The SKU is the entire request for one unit.
    values = {"tenant": tenant, "key": key, "sku": sku}
    claim = text("""
        INSERT INTO tx_reservations(tenant_id, request_key, sku) VALUES (:tenant, :key, :sku)
        ON CONFLICT (tenant_id, request_key) DO NOTHING RETURNING id
    """)
    claimed = await db.scalar(claim, values)
    if claimed is None:
        lookup = text("SELECT id, sku FROM tx_reservations WHERE tenant_id=:tenant AND request_key=:key")
        previous = (await db.execute(lookup, values)).one()
        if previous.sku != sku:
            raise ValueError("key reused with different input")
        return previous.id
    debit = text("""
        UPDATE tx_inventory SET stock=stock-1, sold=sold+1
        WHERE tenant_id=:tenant AND sku=:sku AND stock > 0 RETURNING stock
    """)
    if await db.scalar(debit, values) is None:
        raise SoldOutError
    return claimed


@pytest.mark.usefixtures("inventory")
@pytest.mark.parametrize(("sku", "second_key", "sold"), [(42, "a", 1), (42, "b", 1), (43, "b", 2)])
async def test_two_reservations(engine: AsyncEngine, sku: int, second_key: str, sold: int):
    ready = asyncio.Barrier(2)

    async def request(key: str):
        try:
            async with session_scope(bind=engine) as db:
                await db.connection()
                await ready.wait()
                return await _reserve(db, 1, key, sku)
        except SoldOutError:
            return None

    async with asyncio.timeout(5):
        results = await asyncio.gather(request("a"), request(second_key))
    if second_key == "a":
        assert results[0] == results[1]
    assert len(set(results) - {None}) == sold
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM tx_reservations")) == sold
        counts = text("SELECT stock, sold FROM tx_inventory WHERE tenant_id=1 AND sku=:sku")
        initial = 1 if sku == 42 else 2
        assert (await conn.execute(counts, {"sku": sku})).one() == (initial - sold, sold)


@pytest.mark.usefixtures("inventory")
async def test_same_key_cannot_change_input_or_link_another_tenant(engine: AsyncEngine):
    async with session_scope(bind=engine) as db:
        original = await _reserve(db, 1, "a", 42)
    async with session_scope(bind=engine) as db:
        assert await _reserve(db, 1, "a", 42) == original
    with pytest.raises(ValueError, match="different input"):
        async with session_scope(bind=engine) as db:
            await _reserve(db, 1, "a", 43)
    with pytest.raises(IntegrityError, match="tx_reservations_tenant_id_sku_fkey"):
        async with session_scope(bind=engine) as db:
            await _reserve(db, 2, "a", 42)
