"""Measure a fresh runtime, with optional image and regression limits."""

import argparse
import asyncio
import json
import os
import resource
import subprocess
import sys
import tomllib
from importlib.metadata import distributions
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


async def sample() -> None:
    start = perf_counter()
    from app.main import api, app

    imported = perf_counter()
    scope = {"type": "http", "method": "GET", "path": "/up", "headers": [], "query_string": b"", "root_path": ""}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        if message.get("status", 200) != 200:
            raise RuntimeError("Probe failed")

    async with api.router.lifespan_context(api):
        await app(scope.copy(), receive, send)
        startup = perf_counter()
        for _ in range(100):
            await app(scope.copy(), receive, send)
        before = perf_counter()
        for _ in range(2000):
            await app(scope.copy(), receive, send)
        elapsed = perf_counter() - before
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    sys.stdout.write(
        json.dumps(
            {
                "import_ms": (imported - start) * 1000,
                "startup_ms": (startup - start) * 1000,
                "peak_mib": rss / (1024**2 if sys.platform == "darwin" else 1024),
                "requests_s": 2000 / elapsed,
                "packages": len(list(distributions())),
            }
        )
    )


def command(*args: str, **kwargs) -> str:
    return subprocess.check_output(args, text=True, **kwargs).strip()  # noqa: S603 — fixed argument lists


def measure() -> dict[str, float]:
    with TemporaryDirectory() as env:
        command("uv", "sync", "--locked", "--no-dev", env=os.environ | {"UV_PROJECT_ENVIRONMENT": env})
        runs = [json.loads(command(f"{env}/bin/python", "-m", "maintenance.benchmark", "--sample")) for _ in range(3)]
    result = {key: round(median(run[key] for run in runs), 2) for key in runs[0]}
    start = perf_counter()
    subprocess.run(["just", "test", "-q"], stdout=sys.stderr, check=True)  # noqa: S607 — fixed project recipe
    result["test_s"] = round(perf_counter() - start, 2)
    return result


def check_limits(results: dict[str, float]) -> None:
    limits = tomllib.loads(Path("maintenance/limits.toml").read_text())
    for key, value in results.items():
        if (value < limits[key]) if key == "requests_s" else (value > limits[key]):
            raise SystemExit(f"{key} outside budget {limits[key]}: {value}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--image", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.sample:
        asyncio.run(sample())
        return
    results = measure()
    if args.image:
        image = command("docker", "build", "-q", ".")
        results["image_mib"] = round(
            int(command("docker", "image", "inspect", "--format", "{{.Size}}", image)) / 1024**2, 2
        )
    sys.stdout.write(json.dumps(results, indent=2) + "\n")
    if args.check:
        check_limits(results)


if __name__ == "__main__":
    main()
