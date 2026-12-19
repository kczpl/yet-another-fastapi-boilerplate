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
def redis_server(unused_tcp_port: int):
    # A worker must never consume the developer's jobs or share a queue with another test.
    # Docker can change an automatically assigned host port on restart.
    container = _docker("run", "-d", "--rm", "-p", f"127.0.0.1:{unused_tcp_port}:6379", "redis:8-alpine")
    try:
        yield container, f"redis://127.0.0.1:{unused_tcp_port}/0"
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


@pytest.fixture
def worker_log(tmp_path, redis_server):
    _, url = redis_server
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
        "default,heavy",
    ]
    env = dict(os.environ, TEST_REDIS_URL=url, REDIS_URL=url, LOG_LEVEL="INFO", WORKER_MAX_TASKS_PER_CHILD="100")
    logfile = tmp_path / "prefork.log"
    with logfile.open("w") as out:
        worker = subprocess.Popen(command, env=env, stdout=out, stderr=out)  # noqa: S603 — fixed local test module
        try:
            yield logfile
        finally:
            worker.terminate()
            worker.wait(timeout=15)


def _send(url: str, *names: str, queue: str = "default") -> None:
    with celery.connection_for_write(url) as conn, conn.Producer() as producer:
        for name in names:
            celery.send_task(name, queue=queue, producer=producer)


def _check_heartbeat(url: str, queue: str, worker_log) -> None:
    task = f"tasks.heartbeat_{queue}"
    _send(url, task, queue=queue)
    with Redis.from_url(url, decode_responses=True) as broker:
        row = broker.blpop("probe", timeout=15)
    assert row, worker_log.read_text()[-2000:]
    assert row[1].split(" ", 1)[1] == f"{task} SUCCESS"


def test_worker_resumes_after_redis_restart(redis_server, worker_log):
    container, url = redis_server
    _check_heartbeat(url, "default", worker_log)
    _docker("restart", container)
    _check_heartbeat(url, "heavy", worker_log)


def test_soft_timeout_cleans_up_before_next_job(redis_server, worker_log):
    _, url = redis_server
    with Redis.from_url(url, decode_responses=True) as broker:
        _send(url, "probe.interrupt", "probe.next")
        events = _read_events(broker, worker_log)
    assert [event for _, event in events] == [
        "closed",
        "probe.interrupt FAILURE",
        "probe.next RETRY",
        "probe.next SUCCESS",
    ]
    assert len({pid for pid, _ in events}) == 1
    log = worker_log.read_text()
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
