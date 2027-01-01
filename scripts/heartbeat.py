"""Check both Celery queues from a stream of worker JSON logs."""

import argparse
import json
import sys
from collections.abc import Iterable
from datetime import UTC, datetime

from app.workers.queues import QUEUE_DEFAULT, QUEUE_HEAVY
from scripts.metrics import _events

HEARTBEATS = {QUEUE_DEFAULT: "tasks.heartbeat_default", QUEUE_HEAVY: "tasks.heartbeat_heavy"}


def _completed_at(event: dict, now: datetime) -> datetime | None:
    if event["event"] != "celery_task_completed":
        return None
    queue = event.get("queue")
    if not isinstance(queue, str) or queue not in HEARTBEATS or event.get("task_name") != HEARTBEATS[queue]:
        return None
    timestamp = event.get("timestamp")
    if not isinstance(timestamp, str):
        return None
    try:
        stamp = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    return stamp if stamp.tzinfo and stamp <= now else None


def health(lines: Iterable[str], now: datetime, max_age: int) -> dict:
    latest: dict[str, datetime] = {}
    for event in _events(lines):
        if stamp := _completed_at(event, now):
            queue = event["queue"]
            latest[queue] = max(stamp, latest.get(queue, stamp))

    result = {}
    for queue in HEARTBEATS:
        if queue not in latest:
            result[queue] = {"status": "missing", "last_success": None, "age_s": None}
            continue
        age = (now - latest[queue]).total_seconds()
        result[queue] = {
            "status": "stale" if age > max_age else "ok",
            "last_success": latest[queue].isoformat(),
            "age_s": round(age, 1),
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-age", type=int, default=660, help="maximum heartbeat age in seconds")
    args = parser.parse_args()
    if args.max_age <= 0:
        parser.error("--max-age must be positive")
    result = health(sys.stdin, datetime.now(UTC), args.max_age)
    sys.stdout.write(json.dumps(result) + "\n")
    return int(any(row["status"] != "ok" for row in result.values()))


if __name__ == "__main__":
    sys.exit(main())
