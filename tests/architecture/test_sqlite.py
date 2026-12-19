import ast

from tests.architecture.source import APP_DIR


def _direct_sql(source: str) -> list[int]:
    return [
        call.lineno
        for call in ast.walk(ast.parse(source))
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr in {"execute", "executemany", "executescript", "cursor"}
    ]


def test_detects_raw_execution():
    assert _direct_sql("db.execute('COMMIT')") == [1]
    assert _direct_sql("query(db,'SELECT 1')") == []


def test_features_use_the_timed_sql_helper():
    issues = {
        str(p): rows for p in (APP_DIR / "features").glob("*/repository.py") if (rows := _direct_sql(p.read_text()))
    }
    assert not issues, f"Use query() from app.core.storage with bound parameters: {issues}"
