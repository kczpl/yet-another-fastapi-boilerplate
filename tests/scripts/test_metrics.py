import json

from scripts.metrics import summarize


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
        "max_db_queries": 2,
        "slowest_request_id": "req-20",
    }
    assert post["method"] == "POST"
    assert post["p95_ms"] == 100
    assert post["statuses"] == {"422": 1}
