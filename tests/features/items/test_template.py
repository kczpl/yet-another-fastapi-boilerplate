"""Run the same example removal as a new project and exercise its real application."""

import shutil
import subprocess
import sys
from pathlib import Path

from maintenance.export import remove_example
from tests.architecture.source import PROJECT_ROOT


def test_template_starts_without_items(tmp_path: Path):
    for folder in ("app", "scripts", "tests", "alembic"):
        shutil.copytree(PROJECT_ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__"))
    remove_example(tmp_path)

    probe = """
from importlib.util import find_spec
from pathlib import Path
from fastapi.testclient import TestClient
import app.models
from app.main import api, app as asgi
from app.core.db import Base

assert Path(app.models.__file__).resolve().is_relative_to(Path.cwd())
assert not Base.metadata.tables
with TestClient(asgi) as client:
    assert client.get("/up").status_code == 200
    assert client.get("/ready").status_code == 200
    assert not api.openapi()["paths"]
if find_spec("celery"):
    import app.workers.enqueue
    from app.workers.celery import celery
    celery.loader.import_default_modules()
    assert "tasks.heartbeat_default" in celery.tasks
    assert all(entry["task"] in celery.tasks for entry in celery.conf.beat_schedule.values())
"""
    subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, check=True)  # noqa: S603 — fixed local probe
