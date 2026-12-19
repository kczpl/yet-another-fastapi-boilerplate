import asyncio
from collections.abc import AsyncIterable, Sequence
from ipaddress import ip_network
from uuid import UUID

import pytest
from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import BaseModel
from sqlalchemy import text
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from app.core import security
from app.core.db import engine
from app.core.dependencies import AsyncDb, api_config
from app.core.exceptions import setup_exception_handlers
from app.core.security import (
    MAX_REQUEST_SIZE,
    SECURITY_HEADERS,
    FixedWindowRateLimit,
    IPNetwork,
    LoggingMiddleware,
    SecurityMiddleware,
    setup_security_middleware,
)

CLIENT_IP = "203.0.113.7"


class FakeClock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


async def _ok(scope: Scope, receive: Receive, send: Send) -> None:
    # The route sets its own X-Frame-Options so the tests can see the override.
    await PlainTextResponse("ok", headers={"X-Frame-Options": "SAMEORIGIN"})(scope, receive, send)


def _secured(*, blocked_ips: Sequence[IPNetwork] = (), rate_limit: FixedWindowRateLimit | None = None) -> ASGIApp:
    return SecurityMiddleware(_ok, blocked_ips=blocked_ips, rate_limit=rate_limit)


class Payload(BaseModel):
    name: str


def _app() -> ASGIApp:
    # The middleware and handlers of app.main on a throwaway app without feature routes.
    # Build it in the test: setup reads api_config when it builds the middleware.
    app = FastAPI()
    setup_exception_handlers(app)

    @app.get("/ping")
    async def ping() -> dict:
        return {}

    @app.post("/payload", status_code=201)
    async def payload(body: Payload) -> dict:
        return {}

    return setup_security_middleware(app)


async def _get(app: ASGIApp, path: str = "/", client_ip: str = CLIENT_IP, **headers: str) -> Response:
    transport = ASGITransport(app=app, client=(client_ip, 123))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


async def _post(content: bytes | AsyncIterable[bytes], **headers: str) -> Response:
    async with AsyncClient(transport=ASGITransport(app=_app()), base_url="http://test") as client:
        return await client.post("/payload", content=content, headers=headers)


class TestMiddleware:
    async def test_request_id_is_generated(self):
        resp = await _get(_app(), "/ping")

        assert resp.headers["x-request-id"]

    async def test_request_id_is_propagated(self):
        resp = await _get(_app(), "/ping", **{"X-Request-ID": "req-123"})

        assert resp.headers["x-request-id"] == "req-123"

    @pytest.mark.parametrize("invalid", ["invalid id", "x" * 65])
    async def test_invalid_request_id_is_replaced(self, invalid: str):
        response = await _get(_app(), "/ping", **{"X-Request-ID": invalid})
        assert UUID(response.headers["x-request-id"]).version == 7

    async def test_security_headers_are_set(self):
        resp = await _get(_app(), "/ping")

        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["x-frame-options"] == "DENY"
        assert resp.headers["strict-transport-security"].startswith("max-age=")

    async def test_oversized_body_is_rejected(self):
        resp = await _post(b"{}", **{"Content-Length": str(MAX_REQUEST_SIZE + 1)})

        assert resp.status_code == 413
        assert resp.json()["error"] == "api.general.file_too_large"

    @pytest.mark.parametrize("length", ["invalid", "-1"])
    async def test_invalid_content_length_is_400(self, length: str):
        response = await _post(b"{}", **{"Content-Length": length})
        assert response.status_code == 400

    async def test_chunked_body_cannot_bypass_limit(self, monkeypatch):
        monkeypatch.setattr(security, "MAX_REQUEST_SIZE", 16)

        async def chunks():
            yield b'{"name":'
            yield b'"too much data"}'

        response = await _post(chunks(), **{"Content-Type": "application/json"})
        assert response.status_code == 413
        assert response.json() == {"error": "api.general.file_too_large", "data": {}}

    async def test_body_at_limit_is_accepted(self, monkeypatch):
        body = b'{"name":"ok"}'
        monkeypatch.setattr(security, "MAX_REQUEST_SIZE", len(body))
        response = await _post(body, **{"Content-Type": "application/json"})
        assert response.status_code == 201


class TestLoggingMiddleware:
    async def test_request_is_logged_with_static_event(self):
        with capture_logs(processors=[merge_contextvars]) as logs:
            await _get(_app(), "/ping", **{"X-Request-ID": "req-1"})

        assert len(logs) == 1
        assert logs[0]["event"] == "http_request"
        assert logs[0]["status_code"] == 200
        assert logs[0]["request_id"] == "req-1"
        assert logs[0]["route"] == "/ping"
        assert logs[0]["db_queries"] == 0
        assert CLIENT_IP not in str(logs)

    async def test_unmatched_and_invalid_paths_do_not_enter_logs(self):
        app = FastAPI()
        setup_exception_handlers(app)
        router = APIRouter()

        @router.get("/objects/{key}")
        async def lookup(key: int) -> int:
            return key

        app.include_router(router, prefix="/v1")
        secured = setup_security_middleware(app)
        with capture_logs(processors=[merge_contextvars]) as logs:
            await _get(secured, "/v1/objects/private-value")
            await _get(secured, "/private-value")

        assert "private-value" not in str(logs)
        assert [(entry["route"], entry["status_code"], entry["error_key"]) for entry in logs] == [
            ("/v1/objects/{key}", 422, "validation_error"),
            ("unmatched", 404, "not_found"),
        ]

    async def test_concurrent_requests_have_separate_sql_counts(self):
        app = FastAPI()

        @app.get("/queries/{count}")
        async def queries(count: int, db: AsyncDb) -> None:
            for _ in range(count):
                await db.execute(text("SELECT 1"))

        secured = setup_security_middleware(app)
        try:
            with capture_logs(processors=[merge_contextvars]) as logs:
                await asyncio.gather(
                    _get(secured, "/queries/1", **{"X-Request-ID": "first"}),
                    _get(secured, "/queries/3", **{"X-Request-ID": "second"}),
                )
        finally:
            await engine.dispose()
        assert {entry["request_id"]: entry["db_queries"] for entry in logs} == {"first": 1, "second": 3}
        assert all(entry["db_ms"] >= entry["db_slowest_query_ms"] > 0 for entry in logs)
        assert all(entry["db_pool_wait_ms"] > 0 for entry in logs)

    @pytest.mark.parametrize("path", ["/up", "/ready"])
    async def test_probe_is_not_logged(self, path: str):
        with capture_logs() as logs:
            response = await _get(LoggingMiddleware(_ok), path)

        assert response.status_code == 200
        assert logs == []


class TestSecurityMiddleware:
    async def test_security_headers_replace_route_values(self):
        response = await _get(_secured())

        assert response.text == "ok"
        assert response.headers.get_list("x-frame-options") == ["DENY"]
        for name, value in SECURITY_HEADERS.items():
            assert response.headers[name] == value

    async def test_request_over_limit_gets_429_with_retry_after(self):
        app = _secured(rate_limit=FixedWindowRateLimit(2, 60, clock=FakeClock(125.0)))

        statuses = [(await _get(app)).status_code for _ in range(2)]
        response = await _get(app)

        assert statuses == [200, 200]
        assert response.status_code == 429
        assert response.headers["retry-after"] == "55"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.json() == {"error": "api.general.rate_limit_exceeded", "data": {}}

    async def test_each_client_has_its_own_count(self):
        app = _secured(rate_limit=FixedWindowRateLimit(1, 60, clock=FakeClock(125.0)))

        first = await _get(app, client_ip="203.0.113.7")
        other_client = await _get(app, client_ip="203.0.113.8")
        repeated = await _get(app, client_ip="203.0.113.7")

        assert [first.status_code, other_client.status_code, repeated.status_code] == [200, 200, 429]

    async def test_new_window_resets_the_count(self):
        clock = FakeClock(125.0)
        app = _secured(rate_limit=FixedWindowRateLimit(1, 60, clock=clock))

        await _get(app)
        limited = await _get(app)
        clock.now = 180.0
        next_window = await _get(app)

        assert limited.status_code == 429
        assert next_window.status_code == 200

    @pytest.mark.parametrize("path", ["/up", "/ready"])
    async def test_probe_is_not_rate_limited(self, path: str):
        app = _secured(rate_limit=FixedWindowRateLimit(1, 60, clock=FakeClock(125.0)))

        statuses = [(await _get(app, path)).status_code for _ in range(3)]

        assert statuses == [200, 200, 200]

    async def test_blocked_ip_gets_403_before_the_app(self):
        response = await _get(_secured(blocked_ips=[ip_network("203.0.113.0/24")]))

        assert response.status_code == 403
        assert response.json() == {"error": "api.general.ip_blocked", "data": {}}
        assert response.headers["x-frame-options"] == "DENY"

    async def test_client_outside_blocked_networks_reaches_the_app(self):
        response = await _get(_secured(blocked_ips=[ip_network("198.51.100.0/24"), ip_network("2001:db8::/32")]))

        assert response.status_code == 200
        assert response.text == "ok"

    async def test_blocked_websocket_is_closed_before_the_handshake(self):
        sent: list[Message] = []

        async def receive() -> Message:
            return {"type": "websocket.connect"}

        async def send(message: Message) -> None:
            sent.append(message)

        scope = {"type": "websocket", "path": "/ws", "headers": [], "client": (CLIENT_IP, 123)}
        await _secured(blocked_ips=[ip_network("203.0.113.7/32")])(scope, receive, send)

        assert sent == [{"type": "websocket.close", "code": 1008}]


class TestSecuritySetup:
    async def test_429_keeps_cors_request_id_and_security_headers(self, monkeypatch):
        monkeypatch.setattr(api_config, "RATE_LIMIT_PER_MINUTE", 1)
        app = _app()
        headers = {"Origin": "http://localhost:3000", "X-Request-ID": "limited"}

        await _get(app, "/ping", **headers)
        response = await _get(app, "/ping", **headers)

        assert response.status_code == 429
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
        assert response.headers["x-request-id"] == "limited"
        assert response.headers["x-content-type-options"] == "nosniff"

    async def test_blocked_ips_come_from_config(self, monkeypatch):
        monkeypatch.setattr(api_config, "BLOCKED_IPS", [ip_network("203.0.113.0/24")])

        blocked = await _get(_app(), "/ping")
        allowed = await _get(_app(), "/ping", client_ip="198.51.100.1")

        assert blocked.status_code == 403
        assert allowed.status_code == 200
