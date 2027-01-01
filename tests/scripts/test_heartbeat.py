import json
from datetime import UTC, datetime, timedelta

from scripts.heartbeat import health

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def beat(queue: str, age: int, **overrides) -> str:
    event = {
        "event": "celery_task_completed",
        "queue": queue,
        "task_name": f"tasks.heartbeat_{queue}",
        "timestamp": (NOW - timedelta(seconds=age)).isoformat(),
    }
    return json.dumps(event | overrides)


def test_latest_success_per_queue_survives_noise_and_out_of_order_logs():
    lines = [beat("heavy", 661), beat("default", 660), beat("default", 900), *(["unrelated"] * 1100)]
    result = health(lines, NOW, 660)
    assert result["default"]["status"] == "ok"
    assert result["heavy"] == {"status": "stale", "age_s": 661, "last_success": "2026-11-30T23:48:59+00:00"}


def test_only_completed_heartbeat_on_the_right_queue_counts():
    lines = [
        beat("default", 0),
        beat("heavy", 1, event="celery_task_failed"),
        beat("heavy", 2, task_name="tasks.heartbeat_default"),
        beat("heavy", 3, timestamp="malformed"),
        beat("heavy", 4, timestamp="2026-11-30T23:59:59"),
        beat("heavy", -1),
    ]
    assert health(lines, NOW, 660)["heavy"]["status"] == "missing"
    assert [row["status"] for row in health([], NOW, 660).values()] == ["missing", "missing"]
