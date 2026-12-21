import ast

from tests.architecture.source import PROJECT_ROOT, imported_modules

VERSIONS = PROJECT_ROOT / "alembic" / "versions"
TABLE_OPS = {
    "create_table",
    "drop_table",
    "rename_table",
    "add_column",
    "alter_column",
    "drop_column",
    "create_index",
    "drop_index",
    "create_check_constraint",
    "create_primary_key",
    "create_unique_constraint",
    "drop_constraint",
    "batch_alter_table",
    "create_exclude_constraint",
}


def _missing_schema(call: ast.Call) -> bool:
    if not isinstance(call.func, ast.Attribute) or ast.unparse(call.func.value) != "op":
        return False
    operation = call.func.attr
    if operation not in TABLE_OPS and operation != "create_foreign_key":
        return False
    required = {"source_schema", "referent_schema"} if operation == "create_foreign_key" else {"schema"}
    public = {kw.arg for kw in call.keywords if isinstance(kw.value, ast.Constant) and kw.value.value == "public"}
    return not required <= public


def _imports_app(node: ast.stmt) -> bool:
    return any(name.split(".")[0] == "app" for name in imported_modules(node))


def _problems(source: str) -> list[str]:
    module = ast.parse(source)
    functions = {node.name for node in module.body if isinstance(node, ast.FunctionDef)}
    problems = [f"define {name}()" for name in sorted({"upgrade", "downgrade"} - functions)]
    for node in ast.walk(module):
        if isinstance(node, ast.stmt) and _imports_app(node):
            problems.append(f"line {node.lineno}: keep migrations independent of app")
        if isinstance(node, ast.Call) and _missing_schema(node):
            problems.append(f"line {node.lineno}: specify public schema")
    return problems


def test_revisions_are_static_and_explicit():
    bad = "from app.models import Item\ndef upgrade():\n    op.drop_table('items')"
    assert _problems(bad) == [
        "define downgrade()",
        "line 1: keep migrations independent of app",
        "line 3: specify public schema",
    ]
    good = "def upgrade():\n    op.create_table('items',schema='public')\ndef downgrade():\n    op.drop_table('items',schema='public')"
    assert _problems(good) == []


def test_migration_files():
    assert VERSIONS.is_dir()
    for path in VERSIONS.glob("*.py"):
        assert not (issues := _problems(path.read_text())), f"{path.name}: {issues}"
