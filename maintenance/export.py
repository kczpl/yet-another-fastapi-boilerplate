"""Export the committed template into an empty directory."""

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path


def run(root: Path, *args: str) -> None:
    # Do not let the parent just process select the template checkout's ports and environment.
    local = {line.lstrip("# ").partition("=")[0].strip() for line in Path(".env.example").read_text().splitlines()}
    local.update(
        ("SLOT", "COMPOSE_PROJECT_NAME", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH", "JUST_JUSTFILE")
    )
    env = {key: value for key, value in os.environ.items() if key not in local}
    subprocess.run(args, cwd=root, env=env, check=True)  # noqa: S603 — argument list, no shell


def remove_example(root: Path) -> None:
    for folder in ("app/features", "tests/features"):
        for feature in ("example", "items"):
            directory = root / folder / feature
            if directory.is_dir():
                shutil.rmtree(directory)
    (root / "app/api/__init__.py").write_text(
        'from fastapi import APIRouter\n\nAPI_V1_PREFIX = "/api/v1"\napi_v1_router = APIRouter()\n'
    )
    (root / "tests/architecture/public.py").write_text(
        "FEATURE_ROUTES: dict[tuple[str, str], str] = {}\nAI_ROUTES: set[tuple[str, str]] = set()\n"
    )
    (root / "migrations/0001_tasks.sql").unlink(missing_ok=True)
    if (root / "alembic").is_dir():
        remove_items(root)


def remove_items(root: Path) -> None:
    for path in (
        "alembic/versions/2026_06_13_0900-0001_initial_create_items_table.py",
        "alembic/versions/2026_12_12_1411-c9af666f2e26_enforce_item_checks_and_index.py",
        "tests/factories/item.py",
        "tests/scripts/test_seed.py",
    ):
        (root / path).unlink()
    (root / "app/models.py").write_text("__all__: list[str] = []\n")
    for path in ("app/core/errors.py", "app/workers/registry.py", "app/workers/enqueue.py", "scripts/seed.py"):
        file = root / path
        text, changes = re.subn(r"(?ms)^ *# demo:start\n.*?^ *# demo:end\n?", "", file.read_text())
        if not changes:
            raise SystemExit(f"Missing demo bounds in {path}")
        file.write_text(text)


def rename(root: Path, name: str) -> None:
    project = root / "pyproject.toml"
    project.write_text(
        project.read_text().replace('name = "app"', f'name = "{name}"', 1).replace(', "maintenance"', "")
    )
    http = root / "app/core/http.py"
    http.write_text(http.read_text().replace('title="app"', f'title="{name}"'))
    for filename, heading in (("README.md", "## Quickstart"), ("AGENTS.md", "## Work on this project")):
        path = root / filename
        source = path.read_text()
        path.write_text(f"# {name}\n\n" + source[source.index(heading) :])
    git = root / ".agents/rules/git.md"
    git.write_text(re.sub(r"(?m)^- In the template.*\n  .*\n", "", git.read_text()))
    just = root / "justfile"
    just.write_text(just.read_text().replace("import? 'maintenance/recipes.just'\n", ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", args.name):
        parser.error("Use a lowercase project name with digits and hyphens.")
    root = args.destination.resolve()
    if root.is_relative_to(Path.cwd()) or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        parser.error("Choose an empty directory outside this template.")
    archive = subprocess.check_output(["git", "archive", "HEAD"])  # noqa: S607 — fixed git command
    root.mkdir(exist_ok=True, parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(root, filter="data")
    remove_example(root)
    rename(root, args.name)
    run(root, "git", "init", "-q", "-b", "main")
    run(root, "uv", "lock")
    run(root, "just", "setup")
    run(root, "just", "ruff")
    run(root, "just", "ci")
    sys.stdout.write(f"Ready in {root}. Read AGENTS.md and run just urls.\n")


if __name__ == "__main__":
    main()
