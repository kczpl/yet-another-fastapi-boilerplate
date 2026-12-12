import ast
from pathlib import Path

import pytest

from tests.architecture.source import APP_DIR

FEATURES_DIR = APP_DIR / "features"


def _repository_files() -> list[Path]:
    return sorted([*FEATURES_DIR.glob("*/repository.py"), *FEATURES_DIR.glob("*/repository/**/*.py")])


def _ownership_violations(source: str) -> list[str]:
    # The caller owns the transaction. A repository flushes and never commits.
    found = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"begin", "commit", "rollback"}
        ):
            found.append(f"{node.lineno}: {node.func.attr}()")
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            found.extend(f"{node.lineno}: {node.name}(commit=...)" for arg in arguments if arg.arg == "commit")
    return found


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("async def save(db):\n    await db.commit()", ["2: commit()"]),
        ("async def save(db):\n    async with db.begin():\n        await db.flush()", ["2: begin()"]),
        ("async def save(db):\n    await db.rollback()", ["2: rollback()"]),
        ("async def save(db, *, commit=True):\n    await db.flush()", ["1: save(commit=...)"]),
        ("async def save(db):\n    await db.flush()", []),
    ],
    ids=["commit_call", "implicit_commit", "rollback", "commit_parameter", "flush_only"],
)
def test_finds_commits_and_commit_parameters(source: str, expected: list[str]):
    assert _ownership_violations(source) == expected


def test_repositories_leave_transactions_to_the_caller():
    # A new project can have no feature yet. A wrong scan root must not pass.
    assert FEATURES_DIR.is_dir()
    offenders = [
        f"{path.relative_to(APP_DIR)}:{violation}"
        for path in _repository_files()
        for violation in _ownership_violations(path.read_text())
    ]
    assert offenders == [], "Repositories flush only. Move transaction ownership to the service or session_scope()."
