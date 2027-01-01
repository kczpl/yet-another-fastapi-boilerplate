"""Opt in with just test -s tests/features/items/bench_pagination.py after installing the examples."""

import sys
from datetime import datetime
from statistics import median, quantiles
from time import perf_counter
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.stats import QueryStats, query_stats
from app.features.items.services.list import ListItemsService, ScrollItemsService


async def measure(db: AsyncSession, mode: str, position: tuple[datetime, UUID]) -> tuple[list[UUID], float]:
    stats = QueryStats()
    with query_stats.set(stats):
        start = perf_counter()
        if mode == "cursor":
            rows, _ = await ScrollItemsService(db=db).call(position=position, page_size=25)
        else:
            rows = (await ListItemsService(db=db).call(page=361, page_size=25))["items"]
        elapsed = (perf_counter() - start) * 1000
    assert 0 < stats.count <= (1 if mode == "cursor" else 2)
    return [row.id for row in rows], elapsed


async def test_deep_page(db_session: AsyncSession):
    await db_session.execute(
        text("""
        INSERT INTO public.items (name, description)
        SELECT 'row-' || n, repeat('x', 64) FROM generate_series(1, 10000) n
    """)
    )
    # Clients already have this cursor from the preceding response.
    created_at, item_id = (
        await db_session.execute(
            text("""
        SELECT created_at, id FROM public.items ORDER BY created_at DESC, id DESC OFFSET 8999 LIMIT 1
    """)
        )
    ).one()
    samples: dict[str, list[float]] = {"offset": [], "cursor": []}
    for iteration in range(55):
        order = ["cursor", "offset"] if iteration % 2 else ["offset", "cursor"]
        ids = {}
        for mode in order:
            ids[mode], elapsed = await measure(db_session, mode, (created_at, item_id))
            if iteration >= 5:
                samples[mode].append(elapsed)
        assert len(ids["cursor"]) == 25
        assert ids["cursor"] == ids["offset"]
    for mode, times in samples.items():
        p95 = quantiles(times, n=20, method="inclusive")[18]
        sys.stdout.write(f"{mode} n={len(times)} p50={median(times):.2f}ms p95={p95:.2f}ms\n")
