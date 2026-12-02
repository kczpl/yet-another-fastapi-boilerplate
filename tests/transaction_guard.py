# The transaction guard of the test suite. It watches each AppSession of a test and each task
# publish. A finding fails the test:
# - enqueue_before_commit: application code queues a task while a session holds uncommitted
#   writes of application code. The worker can read the row before the commit, and a failed
#   commit leaves a task for a change that is gone.
# Test setup does not count: factories, test code and repository functions that a test calls.
# A change that is not flushed counts, also one of the test, because the guard cannot see its author.
# A write in a savepoint that rolled back still counts until the transaction ends.
import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from weakref import WeakSet

import greenlet
from sqlalchemy import TextClause, event
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction

from app.core.db import AppSession

ENQUEUE_BEFORE_COMMIT = "enqueue_before_commit"
# Publishers that queue before the commit on purpose, as "path::qualname": reason. A valid reason:
# the task locks the row and so waits for the commit, or the task retries until it sees the row.
ENQUEUE_BEFORE_COMMIT_ALLOWED: dict[str, str] = {}
_WRITE_SQL = ("insert", "update", "delete", "merge")

_ROOT = Path(__file__).parents[1]
_APP = f"{_ROOT}/app/"
_SOURCE_DIRS = (_APP, f"{_ROOT}/tests/")
_SKIPPED_FILES = (f"{_APP}workers/enqueue.py", f"{_APP}core/db.py", __file__, f"{_ROOT}/tests/conftest.py")


@dataclass(frozen=True)
class Finding:
    kind: str
    publisher: str


@dataclass
class TransactionGuard:
    findings: list[Finding] = field(default_factory=list)
    sessions: WeakSet[Session] = field(default_factory=WeakSet)
    app_writers: WeakSet[Session] = field(default_factory=WeakSet)

    @contextmanager
    def watching(self) -> Generator[None]:
        session_class = AppSession.sync_session_class
        listeners = [
            ("after_transaction_create", self._transaction_created),
            ("after_flush", self._flushed),
            ("do_orm_execute", self._executed),
            ("after_transaction_end", self._transaction_ended),
        ]
        for name, listener in listeners:
            event.listen(session_class, name, listener)
        try:
            yield
        finally:
            for name, listener in listeners:
                event.remove(session_class, name, listener)

    def enqueued(self) -> None:
        if not self.app_writers and not any(_has_unflushed_changes(session) for session in self.sessions):
            return
        publisher = _publisher()
        if publisher not in ENQUEUE_BEFORE_COMMIT_ALLOWED:
            self.findings.append(Finding(ENQUEUE_BEFORE_COMMIT, publisher))

    def report(self) -> str:
        lines = [
            "Queue the task after the commit, or register it with on_commit() (services.md).",
            "A test change that is not flushed also counts: flush the test setup.",
        ]
        lines.extend(f"{finding.kind}: {finding.publisher}" for finding in self.findings)
        return "\n".join(lines)

    def _transaction_created(self, session: Session, _transaction: SessionTransaction) -> None:
        self.sessions.add(session)

    def _flushed(self, session: Session, _context: object) -> None:
        self._wrote(session)

    def _executed(self, state: ORMExecuteState) -> None:
        # A FOR UPDATE lock is no write. A task that reads the row only waits for the commit.
        if _is_write(state):
            self._wrote(state.session)

    def _transaction_ended(self, session: Session, transaction: SessionTransaction) -> None:
        if transaction.parent is None:
            self.app_writers.discard(session)

    def _wrote(self, session: Session) -> None:
        if _written_by_app():
            self.app_writers.add(session)


def _has_unflushed_changes(session: Session) -> bool:
    # autoflush is off, so add(), delete() and an attribute change wait for the commit.
    return bool(session.new or session.deleted) or any(session.is_modified(item) for item in session.dirty)


def _is_write(state: ORMExecuteState) -> bool:
    if state.is_insert or state.is_update or state.is_delete:
        return True
    statement = state.statement
    return isinstance(statement, TextClause) and statement.text.lstrip().lower().startswith(_WRITE_SQL)


def _is_setup_writer(path: str) -> bool:
    # Tests also write through repository functions, so the caller of the repository decides.
    relative = path.removeprefix(_APP)
    in_repository = relative.endswith("/repository.py") or "/repository/" in relative
    return path in _SKIPPED_FILES or (relative != path and in_repository)


def _written_by_app() -> bool:
    frame = _awaiting_frame()
    while frame is not None:
        path = frame.f_code.co_filename
        if path.startswith(_SOURCE_DIRS) and not _is_setup_writer(path):
            return path.startswith(_APP)
        frame = frame.f_back
    return False


def _awaiting_frame() -> FrameType | None:
    # SQLAlchemy runs a flush in a greenlet. The frames of the awaiting coroutine are in its parent.
    parent = greenlet.getcurrent().parent
    return parent.gr_frame if parent is not None else sys._getframe(1)


def _publisher() -> str:
    # The caller of the enqueue helper, as path::qualname.
    frame: FrameType | None = sys._getframe(1)
    while frame is not None:
        path = frame.f_code.co_filename
        if path.startswith(_SOURCE_DIRS) and path not in _SKIPPED_FILES:
            return f"{path.removeprefix(f'{_ROOT}/')}::{frame.f_code.co_qualname}"
        frame = frame.f_back
    return "unknown"
