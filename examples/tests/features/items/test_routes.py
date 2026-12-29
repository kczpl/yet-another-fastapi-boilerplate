from importlib.util import find_spec
from uuid import uuid7

import pytest
from httpx import AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from app.core.responses import ErrorResponse, ValidationResponse
from app.main import api
from app.utils.time import utc_now
from tests.factories.item import ItemFactory


class TestItemRoutes:
    async def test_create_item(self, client: AsyncClient):
        resp = await client.post("/api/v1/items", json={"name": "Gadget"})

        assert resp.status_code == 201
        body = resp.json()
        assert body["message"] == "api.general.created"
        assert body["data"]["name"] == "Gadget"
        assert body["data"]["status"] == "active"

    async def test_create_item_with_blank_name(self, client: AsyncClient):
        resp = await client.post("/api/v1/items", json={"name": ""})

        assert resp.status_code == 422
        body = resp.json()
        assert body["error"] == "api.general.validation_error"
        assert body["data"]["details"][0]["field"] == "body.name"

    async def test_create_item_with_too_long_description(self, client: AsyncClient):
        resp = await client.post("/api/v1/items", json={"name": "Gadget", "description": "x" * 10_001})

        assert resp.status_code == 422
        assert resp.json()["data"]["details"][0]["field"] == "body.description"

    @pytest.mark.parametrize("field", ["name", "description"])
    async def test_rejects_null_bytes_before_postgres(self, client: AsyncClient, field: str):
        response = await client.post("/api/v1/items", json={"name": "Valid"} | {field: "a\0b"})
        assert response.status_code == 422
        assert response.json()["data"]["details"][0]["field"] == f"body.{field}"

    async def test_list_items_paginates(self, client: AsyncClient):
        for _ in range(3):
            await ItemFactory.create()

        resp = await client.get("/api/v1/items", params={"page": 2, "page_size": 2})

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["total_count"] == 3
        assert data["total_pages"] == 2
        assert len(data["items"]) == 1

    async def test_list_items_with_page_size_over_limit(self, client: AsyncClient):
        resp = await client.get("/api/v1/items", params={"page_size": 101})

        assert resp.status_code == 422

    async def test_get_item(self, client: AsyncClient):
        item = await ItemFactory.create(name="Findable")

        resp = await client.get(f"/api/v1/items/{item.id}")

        assert resp.status_code == 200
        assert resp.json()["data"]["name"] == "Findable"

    async def test_get_item_not_found(self, client: AsyncClient):
        resp = await client.get("/api/v1/items/00000000-0000-0000-0000-000000000000")

        assert resp.status_code == 404
        assert resp.json()["error"] == "api.items.item_not_found"

    async def test_update_item_changes_only_sent_fields(self, client: AsyncClient):
        item = await ItemFactory.create(name="Old", description="Kept")

        resp = await client.patch(f"/api/v1/items/{item.id}", json={"name": " New "})

        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["name"] == "New"
        assert data["description"] == "Kept"

    async def test_update_item_clears_description_with_null(self, client: AsyncClient):
        item = await ItemFactory.create(description="Old")

        resp = await client.patch(f"/api/v1/items/{item.id}", json={"description": None})

        assert resp.status_code == 200
        assert resp.json()["data"]["description"] is None

    async def test_patch_clears_a_summary_written_after_the_first_read(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        item = await ItemFactory.create(description="Old", summary=None)
        # A worker writes to the row while the session still holds the old attributes.
        await db_session.execute(
            text("UPDATE public.items SET summary = 'Old summary' WHERE id = :id"), {"id": item.id}
        )
        response = await client.patch(f"/api/v1/items/{item.id}", json={"description": "New"})

        assert response.status_code == 200
        await db_session.refresh(item)
        assert item.description == "New"
        assert item.summary is None

    async def test_update_item_rejects_null_name(self, client: AsyncClient):
        item = await ItemFactory.create()

        resp = await client.patch(f"/api/v1/items/{item.id}", json={"name": None})

        assert resp.status_code == 422
        assert resp.json()["data"]["details"][0]["field"] == "body.name"

    async def test_delete_item(self, client: AsyncClient):
        item = await ItemFactory.create()

        resp = await client.delete(f"/api/v1/items/{item.id}")

        assert resp.status_code == 200
        assert resp.json() == {"message": "api.general.deleted", "data": None}
        assert (await client.get(f"/api/v1/items/{item.id}")).status_code == 404

    @pytest.mark.skipif(find_spec("pydantic_ai") is None, reason="requires the ai extra")
    async def test_summarize_enqueues_task(self, client: AsyncClient, mock_celery):
        item = await ItemFactory.create()

        resp = await client.post(f"/api/v1/items/{item.id}/summarize", headers={"X-Request-ID": "req-ai"})

        assert resp.status_code == 202
        mock_celery.assert_called_once_with(args=(str(item.id),), headers={"request_id": "req-ai"})

    @pytest.mark.parametrize("name", [" ", "\t\n"])
    async def test_whitespace_name_is_rejected(self, client: AsyncClient, name: str):
        response = await client.post("/api/v1/items", json={"name": name})
        assert response.status_code == 422

    async def test_item_name_is_trimmed(self, client: AsyncClient):
        response = await client.post("/api/v1/items", json={"name": "  Widget  "})
        assert response.json()["data"]["name"] == "Widget"

    @pytest.mark.parametrize("page", [10, 10**21])
    async def test_out_of_range_page_preserves_metadata(self, client: AsyncClient, page: int):
        await ItemFactory.create()
        response = await client.get("/api/v1/items", params={"page": page})
        assert response.status_code == 200
        assert response.json()["data"] == {
            "items": [],
            "page": page,
            "page_size": 10,
            "total_count": 1,
            "total_pages": 1,
        }


async def test_bad_patch_rejects_unknown_fields_before_sql(client: AsyncClient, db_session: AsyncSession):
    statements = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    connection = (await db_session.connection()).sync_connection
    assert connection is not None
    event.listen(connection, "before_cursor_execute", record)
    try:
        typo = await client.patch(f"/api/v1/items/{uuid7()}", json={"descripton": "wrong"})
        blank = await client.patch(f"/api/v1/items/{uuid7()}", json={"name": " "})
    finally:
        event.remove(connection, "before_cursor_execute", record)
    assert statements == []
    assert typo.status_code == blank.status_code == 422
    assert typo.json()["data"]["details"][0]["type"] == "extra_forbidden"
    assert (await client.post("/api/v1/items", json={"name": "a", "foo": 2})).status_code == 422
    assert (await client.get("/api/v1/items?page_sze=2")).status_code == 422


async def test_openapi_documents_real_error_envelopes(client: AsyncClient):
    path = "/api/v1/items/{item_id}"
    url = path.format(item_id=uuid7())
    errors = api.openapi()["paths"][path]["patch"]["responses"]
    for status, body, model in [(422, {"name": ""}, ValidationResponse), (404, {"name": "X"}, ErrorResponse)]:
        response = await client.patch(url, json=body)
        assert response.status_code == status
        assert model.model_validate(response.json()).model_dump() == response.json()
        schema = errors[str(status)]["content"]["application/json"]["schema"]
        assert schema == {"$ref": f"#/components/schemas/{model.__name__}"}


@pytest.mark.parametrize(("path", "budget"), [("/api/v1/items", 2), ("/api/v1/items/cursor", 1)])
async def test_list_query_budget_is_independent_of_page_size(client: AsyncClient, path: str, budget: int):
    stamp = utc_now()
    ids = [(await ItemFactory.create(created_at=stamp)).id for _ in range(51)]
    expected = sorted(map(str, ids), reverse=True)

    for size in (1, 10, 50):
        with capture_logs(processors=[merge_contextvars]) as logs:
            response = await client.get(path, params={"page_size": size})
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["data"]["items"]] == expected[:size]
        assert [entry["db_queries"] for entry in logs if entry["event"] == "http_request"] == [budget]


async def test_cursor_order_and_end_with_equal_timestamps(client: AsyncClient):
    stamp = utc_now()
    ids = [(await ItemFactory.create(created_at=stamp)).id for _ in range(4)]
    path = "/api/v1/items/cursor"
    first = (await client.get(path, params={"page_size": 2})).json()["data"]
    assert first["has_more"]
    assert first["next_cursor"]
    await ItemFactory.create()
    second = (await client.get(path, params={"page_size": 2, "after": first["next_cursor"]})).json()["data"]
    assert not second["has_more"]
    assert second["next_cursor"] is None
    assert [row["id"] for row in first["items"] + second["items"]] == sorted(map(str, ids), reverse=True)


async def test_cursor_empty_and_invalid_input(client: AsyncClient):
    path = "/api/v1/items/cursor"
    assert (await client.get(path)).json()["data"] == {"items": [], "has_more": False, "next_cursor": None}
    for after in ["", "invalid", "2026-01-02T00:00:00.000000Z_bad", "a" * 100]:
        assert (await client.get(path, params={"after": after})).status_code == 422


@pytest.mark.skipif(find_spec("pydantic_ai") is None, reason="requires the ai extra")
async def test_broker_failure_does_not_report_acceptance(client: AsyncClient, mock_celery):
    from kombu.exceptions import OperationalError

    mock_celery.side_effect = OperationalError("private-value")
    item = await ItemFactory.create()
    response = await client.post(f"/api/v1/items/{item.id}/summarize")
    assert response.status_code == 503
    assert response.json() == {"error": "api.general.publish_unavailable", "data": {}}
