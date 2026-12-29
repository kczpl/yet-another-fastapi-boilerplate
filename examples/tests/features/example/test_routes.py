from uuid import UUID, uuid7

import pytest
from httpx import AsyncClient
from structlog.contextvars import merge_contextvars
from structlog.testing import capture_logs

from app.core.storage import transaction
from app.features.example import repository


async def test_real_file_survives_the_write_request(client: AsyncClient):
    title = "a quote ' and an emoji 🐍"
    with capture_logs(processors=[merge_contextvars]) as logs:
        created = await client.post("/api/v1/tasks", json={"title": title})
        assert created.status_code == 201
        key = UUID(created.json()["data"])
        assert key.version == 7
        found = await client.get(f"/api/v1/tasks/{key}")
    assert found.status_code == 200
    assert found.json()["data"] == title
    assert [entry["db_queries"] for entry in logs] == [1, 1]
    assert title not in str(logs)


async def test_list_reads_one_query_at_each_page_size(client: AsyncClient):
    tasks = [(uuid7(), f"Task {index}") for index in range(51)]
    with transaction() as db:
        for key, title in tasks:
            repository.insert(db, key, title)

    expected = [title for _, title in sorted(tasks, reverse=True)]
    for limit in (1, 10, 50):
        with capture_logs(processors=[merge_contextvars]) as logs:
            response = await client.get("/api/v1/tasks", params={"limit": limit})
        assert response.status_code == 200
        assert response.json()["data"] == expected[:limit]
        assert [entry["db_queries"] for entry in logs if entry["event"] == "http_request"] == [1]


@pytest.mark.parametrize("limit", [0, 101])
async def test_invalid_list_limit_runs_no_sql(client: AsyncClient, limit: int):
    with capture_logs() as logs:
        response = await client.get("/api/v1/tasks", params={"limit": limit})
    assert response.status_code == 422
    assert logs[0]["db_queries"] == 0


async def test_missing_task(client: AsyncClient):
    resp = await client.get(f"/api/v1/tasks/{uuid7()}")
    assert resp.status_code == 404
    assert resp.json()["error"] == "api.general.not_found"


@pytest.mark.parametrize("body", [{"title": "  "}, {"title": "x", "extra": 0}, {"title": "x" * 201}])
async def test_invalid_input_never_takes_the_writer_lock(client: AsyncClient, body):
    with transaction(), capture_logs() as logs:
        response = await client.post("/api/v1/tasks", json=body)
    assert response.status_code == 422
    assert logs[0]["db_queries"] == 0


async def test_contended_write_is_retryable(client: AsyncClient):
    with transaction():
        response = await client.post("/api/v1/tasks", json={"title": "locked"})
    assert response.status_code == 503
    assert response.json()["error"] == "api.general.storage_busy"
    assert (await client.post("/api/v1/tasks", json={"title": "free"})).status_code == 201


def test_database_constraints_reject_invalid_values():
    import sqlite3
    from uuid import uuid4

    from scripts.storage import migrate

    migrate()
    with transaction() as db:
        for key, title in [(str(uuid4()), "bad version"), (str(uuid7()), " "), (str(uuid7()), "x" * 201)]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO tasks(id,title) VALUES(?,?)", (key, title))
