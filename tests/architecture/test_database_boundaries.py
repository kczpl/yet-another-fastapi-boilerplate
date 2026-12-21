import ast

from tests.architecture.source import imported_modules
from tests.architecture.test_transaction_ownership import _repository_files

OWNERS = {
    "app.core.db.session_scope",
    "app.core.db.get_db",
    "app.core.db.SessionLocal",
    "app.core.transactions.retry_transaction",
    "sqlalchemy.ext.asyncio.async_sessionmaker",
}


def _transaction_owners(source: str) -> list[str]:
    return [module for node in ast.walk(ast.parse(source)) for module in imported_modules(node) if module in OWNERS]


def test_repositories_use_the_callers_session():
    assert _transaction_owners("from app.core.db import session_scope as scope") == ["app.core.db.session_scope"]
    assert _transaction_owners("from sqlalchemy.ext.asyncio import AsyncSession") == []
    issues = {str(path): names for path in _repository_files() if (names := _transaction_owners(path.read_text()))}
    assert not issues, f"Accept a session from the transaction owner: {issues}"
