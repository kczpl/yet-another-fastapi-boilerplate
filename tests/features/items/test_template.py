"""Exercise the feature removal steps in an isolated copy with no example imports."""

import ast
import shutil
import subprocess
import sys
from pathlib import Path

from tests.architecture.source import APP_DIR


def _remove_functions(path: Path, names: set[str]) -> None:
    module = ast.parse(path.read_text())
    module.body = [
        node
        for node in module.body
        if not (isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in names)
    ]
    path.write_text(ast.unparse(module))


def test_template_starts_without_items(tmp_path: Path):
    app = tmp_path / "app"
    shutil.copytree(APP_DIR, app, ignore=shutil.ignore_patterns("items", "__pycache__"))
    router = app / "api/__init__.py"
    base = router.read_text().split("api_v1_router.include_router(routes.router)")[0]
    router.write_text(
        base.replace("from app.features.items import routes", "").replace("from importlib.util import find_spec", "")
    )
    (app / "models.py").write_text("__all__: list[str] = []")
    _remove_functions(app / "workers/registry.py", {"summarize_item_task", "example_cleanup_task"})
    enqueue = app / "workers/enqueue.py"
    enqueue.write_text(enqueue.read_text().replace("from app.workers.registry import summarize_item_task", ""))
    _remove_functions(enqueue, {"enqueue_summarize_item"})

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
