# Fails a test that queues a task while a session holds uncommitted writes. The worker can read the
# row before the commit, and a failed commit leaves a task for a change that is gone.
from collections.abc import Generator
from contextlib import contextmanager

import pytest
from sqlalchemy import TextClause, event
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction


class TransactionGuard:
    def __init__(self) -> None:
        self._open: set[Session] = set()
        self._wrote: set[Session] = set()

    @contextmanager
    def watching(self) -> Generator[None]:
        listeners = {
            "after_transaction_create": self._created,
            "after_flush": self._flushed,
            "do_orm_execute": self._executed,
            "after_transaction_end": self._ended,
        }
        for name, listener in listeners.items():
            event.listen(Session, name, listener)
        try:
            yield
        finally:
            for name, listener in listeners.items():
                event.remove(Session, name, listener)

    def check_publish(self) -> None:
        if self._wrote or any(_has_unflushed_changes(session) for session in self._open):
            pytest.fail("Commit the transaction before you queue a task (services.md).")

    def _created(self, session: Session, _transaction: SessionTransaction) -> None:
        self._open.add(session)

    def _flushed(self, session: Session, _context: object) -> None:
        self._wrote.add(session)

    def _executed(self, state: ORMExecuteState) -> None:
        # A FOR UPDATE lock is no write. A task that reads the row only waits for the commit.
        if _is_write(state):
            self._wrote.add(state.session)

    def _ended(self, session: Session, transaction: SessionTransaction) -> None:
        if transaction.parent is None:
            self._open.discard(session)
            self._wrote.discard(session)


def _has_unflushed_changes(session: Session) -> bool:
    # autoflush is off, so add(), delete() and an attribute change wait for the commit.
    return bool(session.new or session.deleted) or any(session.is_modified(item) for item in session.dirty)


def _is_write(state: ORMExecuteState) -> bool:
    # The guard reads only the first word of raw SQL. It misses WITH ... INSERT, a write after a comment,
    # TRUNCATE and COPY.
    if isinstance(state.statement, TextClause):
        return state.statement.text.lstrip().lower().startswith(("insert", "update", "delete", "merge"))
    return state.is_insert or state.is_update or state.is_delete
