"""Measure startup, the liveness probe and a JSON request in a fresh ASGI process."""

import asyncio
import json
import os
import resource
import sys
from contextlib import redirect_stderr
from importlib.metadata import distributions
from time import perf_counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Scope

WARMUP = 100
SAMPLES = 2000


def _check_response(message: Message, path: str, expected: bytes, *, check_request_id: bool) -> None:
    if message["type"] == "http.response.body":
        if message["body"] != expected:
            raise RuntimeError(f"{path} returned an unexpected body")
        return
    if message["status"] != 200:
        raise RuntimeError(f"{path} returned {message['status']}")
    if check_request_id and not any(name.lower() == b"x-request-id" for name, _ in message["headers"]):
        raise RuntimeError(f"{path} skipped request logging")


async def _measure(app: ASGIApp, path: str, body: bytes, expected: bytes) -> tuple[float, list[float]]:
    scope: Scope = {
        "type": "http",
        "http_version": "1.1",
        "scheme": "http",
        "method": "POST" if body else "GET",
        "path": path,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        if body
        else [],
        "query_string": b"",
        "root_path": "",
        "client": ("127.0.0.1", 12345),
    }

    async def receive() -> Message:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: Message) -> None:
        _check_response(message, path, expected, check_request_id=bool(body))

    await app(scope.copy(), receive, send)
    first = perf_counter()
    for _ in range(WARMUP):
        await app(scope.copy(), receive, send)
    times = []
    for _ in range(SAMPLES):
        before = perf_counter()
        await app(scope.copy(), receive, send)
        times.append(perf_counter() - before)
    return first, sorted(times)


async def sample() -> None:
    start = perf_counter()
    from app.main import api, app

    imported = perf_counter()
    async with api.router.lifespan_context(api):
        startup, probe = await _measure(app, "/up", b"", b"OK")

        # Register the sample only in this process, after the cold start.
        from fastapi import APIRouter

        from app.api import API_V1_PREFIX
        from app.core.requests import RequestSchema
        from app.core.responses import APIResponse

        class Text(RequestSchema):
            text: str

        router = APIRouter()

        @router.post("/_benchmark", response_model=APIResponse[int])
        async def words(body: Text) -> APIResponse[int]:
            return APIResponse(data=len(body.text.split()))

        api.include_router(router, prefix=API_V1_PREFIX)
        _, post = await _measure(
            app, f"{API_V1_PREFIX}/_benchmark", b'{"text":"one two three"}', b'{"message":null,"data":3}'
        )

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    results = {
        "import_ms": round((imported - start) * 1000, 2),
        "startup_ms": round((startup - start) * 1000, 2),
        "peak_mib": round(rss / (1024**2 if sys.platform == "darwin" else 1024), 2),
        "requests_s": round(SAMPLES / sum(probe)),
        "api_requests_s": round(SAMPLES / sum(post)),
        "api_p50_us": round(post[SAMPLES // 2 - 1] * 1e6, 2),
        "api_p95_us": round(post[SAMPLES * 95 // 100 - 1] * 1e6, 2),
        "packages": len(list(distributions())),
    }
    sys.stdout.write(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    # Keep rate limiting and JSON log formatting in the sample. Exclude terminal output.
    os.environ.update(RATE_LIMIT_PER_MINUTE=str(1 + WARMUP + SAMPLES), LOG_LEVEL="INFO")
    with open(os.devnull, "w") as sink, redirect_stderr(sink):
        asyncio.run(sample())
