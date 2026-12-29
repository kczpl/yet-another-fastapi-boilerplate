import json
import subprocess
import sys

import pytest
from starlette.responses import Response

from scripts.benchmark import _measure


def test_benchmark_measures_the_probe_and_the_api_in_a_fresh_process(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    run = subprocess.run([sys.executable, "-m", "scripts.benchmark"], check=True, capture_output=True, timeout=30)
    report = json.loads(run.stdout)
    assert report["startup_ms"] >= report["import_ms"] > 0
    assert report["requests_s"] > 0
    assert report["api_requests_s"] > 0
    assert 0 < report["api_p50_us"] <= report["api_p95_us"]
    assert b"http_request" not in run.stderr


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (Response(status_code=429), "returned 429"),
        (Response(b"ok"), "skipped request logging"),
        (Response(b"wrong", headers={"X-Request-ID": "test"}), "unexpected body"),
    ],
)
async def test_benchmark_rejects_misleading_samples(response: Response, error: str):
    with pytest.raises(RuntimeError, match=error):
        await _measure(response, "/api/v1/_benchmark", b"{}", b"ok")
