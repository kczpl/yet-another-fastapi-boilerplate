"""Measure the first successful probe and steady-state ASGI throughput."""

import asyncio
import json
import resource
import sys
from importlib.metadata import distributions
from time import perf_counter


async def sample() -> None:
    start = perf_counter()
    from app.main import api, app

    imported = perf_counter()
    scope = {"type": "http", "method": "GET", "path": "/up", "headers": [], "query_string": b"", "root_path": ""}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        if message.get("status", 200) != 200:
            raise RuntimeError("Probe failed")

    async with api.router.lifespan_context(api):
        await app(scope.copy(), receive, send)
        startup = perf_counter()
        for _ in range(100):
            await app(scope.copy(), receive, send)
        before = perf_counter()
        for _ in range(2000):
            await app(scope.copy(), receive, send)
        elapsed = perf_counter() - before
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    results = {
        "import_ms": round((imported - start) * 1000, 2),
        "startup_ms": round((startup - start) * 1000, 2),
        "peak_mib": round(rss / (1024**2 if sys.platform == "darwin" else 1024), 2),
        "requests_s": round(2000 / elapsed),
        "packages": len(list(distributions())),
    }
    sys.stdout.write(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(sample())
