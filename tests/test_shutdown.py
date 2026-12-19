import asyncio
import socket
import subprocess
import sys

import uvicorn
from httpx import AsyncClient

from app.main import app


def test_shutdown_finishes_the_response_before_lifespan_cleanup():
    # The application changes global log handlers and Uvicorn installs signal handlers.
    subprocess.run([sys.executable, "-m", "tests.test_shutdown"], check=True, timeout=20)


async def _serve() -> None:
    draining = asyncio.Event()
    events = []

    class Server(uvicorn.Server):
        async def shutdown(self, sockets=None):
            draining.set()
            await super().shutdown(sockets)

    async def hold_response(scope, receive, send):
        async def observe(message):
            if message["type"] == "http.response.body":
                server.should_exit = True
                await draining.wait()
                events.append("body")
            if message["type"] == "lifespan.shutdown.complete":
                events.append("closed")
            await send(message)

        await app(scope, receive, observe)

    server = Server(uvicorn.Config(hold_response, log_config=None, ws="none", timeout_graceful_shutdown=5))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
            tasks.create_task(server.serve(sockets=[listener]))
            async with AsyncClient(trust_env=False) as client:
                response = await client.get(f"http://127.0.0.1:{port}/up")
    assert response.status_code == 200
    assert response.content == b"OK"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert events == ["body", "closed"]


if __name__ == "__main__":
    asyncio.run(_serve())
