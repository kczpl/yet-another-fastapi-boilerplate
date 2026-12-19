import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from operator import itemgetter

FIELDS = {"method", "route", "request_id", "status_code", "duration_ms", "db_queries", "db_ms"}


def _percentile(samples: list[dict], field: str, percent: int) -> float | None:
    values = sorted(s[field] for s in samples if isinstance(s.get(field), int | float))
    if not values:
        return None
    return values[math.ceil(len(values) * percent / 100) - 1]


def _events(lines: Iterable[str]) -> Iterator[dict]:
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and isinstance(event.get("event"), str):
            yield event


def summarize(lines: Iterable[str]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in _events(lines):
        if event["event"] == "http_request" and event.keys() >= FIELDS:
            groups[event["method"], event["route"]].append(event)

    return [
        {
            "method": method,
            "route": route,
            "requests": len(samples),
            "statuses": Counter(str(s["status_code"]) for s in samples),
            "p50_ms": _percentile(samples, "duration_ms", 50),
            "p95_ms": _percentile(samples, "duration_ms", 95),
            **_db_metrics(samples),
            "slowest_request_id": max(samples, key=itemgetter("duration_ms"))["request_id"],
        }
        for (method, route), samples in sorted(groups.items())
    ]


def _db_metrics(samples: list[dict]) -> dict:
    return {
        "db_p95_ms": _percentile(samples, "db_ms", 95),
        "db_pool_wait_p95_ms": _percentile(samples, "db_pool_wait_ms", 95),
        "db_slowest_query_ms": _percentile(samples, "db_slowest_query_ms", 100),
        "max_db_queries": _percentile(samples, "db_queries", 100),
    }


TASK_EVENTS = {
    "celery_task_completed",
    "celery_task_failed",
    "celery_task_retry",
    "celery_task_enqueued",
    "celery_publish_failed",
    "celery_publish_rejected",
}


def worker_metrics(lines: Iterable[str]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in _events(lines):
        if event["event"] in TASK_EVENTS and event.get("task_name"):
            groups[event["task_name"], event.get("queue") or "unknown"].append(event)
    return [
        {
            "task_name": name,
            "queue": queue,
            "events": Counter(s["event"] for s in samples),
            "p50_ms": _percentile(samples, "duration_ms", 50),
            "p95_ms": _percentile(samples, "duration_ms", 95),
            "queue_wait_p95_ms": _percentile([s for s in samples if "duration_ms" in s], "queue_wait_ms", 95),
            "publish_p95_ms": _percentile(samples, "publish_ms", 95),
            **_db_metrics(samples),
        }
        for (name, queue), samples in sorted(groups.items())
    ]


def trace(lines: Iterable[str], identifier: str) -> list[dict]:
    matching = (e for e in _events(lines) if identifier in (e.get("request_id"), e.get("task_id")))
    return sorted(matching, key=lambda e: e.get("timestamp", ""))


def _is_failure(event: dict) -> bool:
    if event["event"] == "http_request":
        return event.get("status_code", 0) >= 400
    return event["event"] in {
        "celery_task_failed",
        "celery_publish_failed",
        "celery_publish_rejected",
        "readiness_check_failed",
    }


def errors(lines: Iterable[str]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    keys = ("event", "method", "route", "status_code", "task_name", "error_key", "error_type")
    for event in _events(lines):
        if not _is_failure(event):
            continue
        groups[tuple(event.get(key) for key in keys)].append(event)
    result = []
    for group, samples in groups.items():
        fields = {key: value for key, value in zip(keys, group, strict=True) if value is not None}
        last = max(samples, key=lambda event: event.get("timestamp", ""))
        result.append(dict(fields, count=len(samples), request_id=last.get("request_id"), task_id=last.get("task_id")))
    return sorted(result, key=itemgetter("count"), reverse=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("http", "workers", "errors", "trace"), nargs="?", default="http")
    parser.add_argument("identifier", nargs="?")
    args = parser.parse_args()
    if args.mode == "trace":
        if not args.identifier:
            parser.error("trace requires a request or task ID")
        result = trace(sys.stdin, args.identifier)
    else:
        handler = {"http": summarize, "workers": worker_metrics, "errors": errors}[args.mode]
        result = handler(sys.stdin)
    sys.stdout.write(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
