import ast

import pytest

from tests.architecture.source import APP_DIR, python_files

# Ruff ASYNC210 checks direct HTTP calls. Also catch synchronous client constructors.
SYNC_CLIENTS = {
    "httpx.Client",
    "requests.Session",
    "requests.session",
    "requests.sessions.Session",
    "http.client.HTTPConnection",
    "http.client.HTTPSConnection",
    "urllib3.PoolManager",
}


class _Calls(ast.NodeVisitor):
    def __init__(self):
        self.aliases: dict[str, str] = {}
        self.problems: list[str] = []
        self.in_async = False

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            self.aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self.aliases[alias.asname] = alias.name

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        previous, aliases = self.in_async, self.aliases.copy()
        self.in_async = isinstance(node, ast.AsyncFunctionDef)
        self.generic_visit(node)
        self.in_async, self.aliases = previous, aliases

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    def visit_Call(self, node: ast.Call) -> None:
        root, dot, member = ast.unparse(node.func).partition(".")
        name = self.aliases.get(root, root) + dot + member
        if name == "asyncio.run" or (self.in_async and name in SYNC_CLIENTS):
            self.problems.append(f"{node.lineno}: {name}")
        self.generic_visit(node)


def _problems(source: str) -> list[str]:
    tree = ast.parse(source)
    calls = _Calls()
    calls.visit(tree)
    return calls.problems


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from asyncio import run as start\nstart(job())", ["2: asyncio.run"]),
        ("import httpx as h\nasync def call(): h.Client()", ["2: httpx.Client"]),
        ("from requests import Session\nasync def call(): Session()", ["2: requests.Session"]),
        ("async def call(): httpx.AsyncClient()", []),
        ("async def call():\n    def blocking(): httpx.Client()\n    await asyncio.to_thread(blocking)", []),
    ],
)
def test_blocking_calls_and_aliases(source: str, expected: list[str]):
    assert _problems(source) == expected


def test_app_uses_the_existing_event_loop_and_async_clients():
    failures = [
        f"{path.relative_to(APP_DIR)}:{problem}"
        for path in python_files(APP_DIR)
        if path != APP_DIR / "workers" / "runner.py"
        for problem in _problems(path.read_text())
    ]
    assert not failures, f"Use await, an async client or asyncio.to_thread for blocking work: {failures}"
