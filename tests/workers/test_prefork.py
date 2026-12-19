import json
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("celery")

from redis import Redis

from app.workers.celery import celery


def _docker(*args: str) -> str:
    command = [shutil.which("docker") or "docker", *args]
    return subprocess.check_output(command, text=True).strip()  # noqa: S603 — fixed test commands


@pytest.fixture
def broker_url():
    # A worker must never consume the developer's jobs or share a queue with another test.
    container = _docker("run", "-d", "--rm", "-p", "127.0.0.1::6379", "redis:8-alpine")
    try:
        port = _docker("port", container, "6379/tcp").rsplit(":", 1)[1]
        yield f"redis://127.0.0.1:{port}/0"
    finally:
        _docker("rm", "-f", container)


def _read_events(broker, logfile):
    events = []
    while len(events) < 5:
        row = broker.blpop("probe", timeout=15)
        assert row, logfile.read_text()[-2000:]
        events.append(row[1].split(" ", 1))
        if events[-1][1] == "probe.next SUCCESS":
            break
    return events


def test_soft_timeout_cleans_up_before_next_job(tmp_path, broker_url):
    url = broker_url
    command = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "tests.workers.prefork_app:celery",
        "worker",
        "--pool=prefork",
        "--concurrency=1",
        "--without-gossip",
        "--without-mingle",
        "--loglevel=info",
        "-Q",
        "default",
    ]
    env = dict(os.environ, TEST_REDIS_URL=url, REDIS_URL=url, LOG_LEVEL="INFO", WORKER_MAX_TASKS_PER_CHILD="100")
    logfile = tmp_path / "prefork.log"
    with Redis.from_url(url, decode_responses=True) as broker, logfile.open("w") as out:
        worker = subprocess.Popen(command, env=env, stdout=out, stderr=out)  # noqa: S603 — fixed local test module
        try:
            with celery.connection_for_write(url) as conn, conn.Producer() as producer:
                for name in ("probe.interrupt", "probe.next"):
                    celery.send_task(name, queue="default", producer=producer)
            events = _read_events(broker, logfile)
        finally:
            worker.terminate()
            worker.wait(timeout=15)
    assert [event for _, event in events] == [
        "closed",
        "probe.interrupt FAILURE",
        "probe.next RETRY",
        "probe.next SUCCESS",
    ]
    assert len({pid for pid, _ in events}) == 1
    log = logfile.read_text()
    assert "SoftTimeLimitExceeded" in log
    tasks = [json.loads(line) for line in log.splitlines() if line.startswith("{") and '"duration_ms"' in line]
    assert [(t["event"], t["retry_count"], t["db_queries"]) for t in tasks] == [
        ("celery_task_failed", 0, 1),
        ("celery_task_retry", 0, 0),
        ("celery_task_completed", 1, 1),
    ]
    assert all(t["queue_wait_ms"] >= 0 for t in tasks)
    assert tasks[-1]["db_pool_wait_ms"] >= 0
    assert tasks[-1]["db_slowest_query_ms"] > 0
