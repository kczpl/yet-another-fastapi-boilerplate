from httpx import AsyncClient
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs


async def test_counts_words_without_logging_input(client: AsyncClient):
    with capture_logs(processors=[merge_contextvars]) as logs:
        response = await client.post("/api/v1/words", json={"text": "very-private    text"})

    assert response.status_code == 200
    assert response.json()["data"] == 2
    assert logs[0]["request_id"] == response.headers["x-request-id"]
    assert "very-private" not in str(logs)


async def test_rejects_unknown_input(client: AsyncClient):
    response = await client.post("/api/v1/words", json={"text": "hi", "typo": 1})
    assert response.status_code == 422
    assert response.json()["error"] == "api.general.validation_error"
