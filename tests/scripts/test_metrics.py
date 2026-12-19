import json

from scripts.metrics import errors, summarize, trace, worker_metrics


def test_metrics_group_requests_and_keep_the_slowest_request_id():
    def request(ms: int, method: str, status: int) -> str:
        return json.dumps(
            {
                "event": "http_request",
                "method": method,
                "route": "/objects/{key}",
                "request_id": f"req-{ms}",
                "duration_ms": ms,
                "status_code": status,
                "db_queries": ms % 3,
                "db_ms": ms / 2,
                "db_pool_wait_ms": ms,
                "db_slowest_query_ms": ms / 3,
            }
        )

    lines = ["Starting server", "{}", '{"event":"http_request"}', request(100, "POST", 422)]
    lines += [request(ms, "GET", 200) for ms in range(19, 0, -1)]
    lines.append(request(20, "GET", 500))
    get, post = summarize(lines)
    assert get == {
        "method": "GET",
        "route": "/objects/{key}",
        "requests": 20,
        "statuses": {"200": 19, "500": 1},
        "p50_ms": 10,
        "p95_ms": 19,
        "db_p95_ms": 9.5,
        "db_pool_wait_p95_ms": 19,
        "db_slowest_query_ms": 20 / 3,
        "max_db_queries": 2,
        "slowest_request_id": "req-20",
    }
    assert post["method"] == "POST"
    assert post["p95_ms"] == 100
    assert post["statuses"] == {"422": 1}


def test_attempt_metrics_separate_publish_wait_and_processing():
    task = {"task_name": "work", "queue": "heavy", "task_id": "42"}
    lines = [
        json.dumps(task | {"event": "celery_task_enqueued", "publish_ms": 4, "queue_wait_ms": 500}),
        json.dumps(task | {"event": "celery_task_started", "queue_wait_ms": 100}),
        json.dumps(task | {"event": "celery_task_retry", "duration_ms": 8, "queue_wait_ms": 7}),
        json.dumps(task | {"event": "celery_task_completed", "duration_ms": 22, "queue_wait_ms": 5, "db_queries": 2}),
        json.dumps(task | {"event": "celery_task_failed", "queue": "default", "duration_ms": 100}),
    ]
    default, heavy = worker_metrics(lines)
    assert default["p95_ms"] == 100
    assert default["queue_wait_p95_ms"] is None
    assert (heavy["p50_ms"], heavy["p95_ms"], heavy["queue_wait_p95_ms"], heavy["publish_p95_ms"]) == (8, 22, 7, 4)
    assert heavy["events"]["celery_task_retry"] == 1
    assert heavy["max_db_queries"] == 2


def test_trace_matches_exact_ids_and_errors_group_by_route():
    first = {"event": "http_request", "status_code": 422, "route": "/a", "request_id": "req", "timestamp": "01"}
    second = first | {"request_id": "req-longer", "timestamp": "03"}
    job = {"event": "celery_task_failed", "request_id": "req", "task_id": "job", "timestamp": "02"}
    lines = ["not JSON", *map(json.dumps, [job, first, second, first | {"status_code": 200, "request_id": "ok"}])]
    assert trace(lines, "req") == [first, job]
    assert trace(lines, "job") == [job]
    assert [(e["count"], e["request_id"]) for e in errors(lines)] == [(2, "req-longer"), (1, "req")]
