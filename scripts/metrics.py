import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from operator import itemgetter

FIELDS = {"method", "route", "request_id", "status_code", "duration_ms", "db_queries", "db_ms"}


def _percentile(samples: list[dict], field: str, percent: int) -> float:
    values = sorted(sample[field] for sample in samples)
    return values[math.ceil(len(values) * percent / 100) - 1]


def _requests(lines: Iterable[str]) -> Iterator[dict]:
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("event") == "http_request" and event.keys() >= FIELDS:
            yield event


def summarize(lines: Iterable[str]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in _requests(lines):
        groups[event["method"], event["route"]].append(event)

    return [
        {
            "method": method,
            "route": route,
            "requests": len(samples),
            "statuses": Counter(str(s["status_code"]) for s in samples),
            "p50_ms": _percentile(samples, "duration_ms", 50),
            "p95_ms": _percentile(samples, "duration_ms", 95),
            "db_p95_ms": _percentile(samples, "db_ms", 95),
            "max_db_queries": max(s["db_queries"] for s in samples),
            "slowest_request_id": max(samples, key=itemgetter("duration_ms"))["request_id"],
        }
        for (method, route), samples in sorted(groups.items())
    ]


if __name__ == "__main__":
    sys.stdout.write(json.dumps(summarize(sys.stdin), indent=2) + "\n")
