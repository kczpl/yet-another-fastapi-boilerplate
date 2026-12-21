---
paths:
  - "tests/**"
---

# Testing

Use pytest + pytest-asyncio in auto mode. Tests and async fixtures use the same session loop,
so pooled DB connections don't cross loops. `just test` waits for PostgreSQL 18 readiness.
`[tool.pytest]` enables `strict` and turns warnings into errors. To ignore a third-party
warning, add an exact `filterwarnings` entry with the reason.

Schemas come from Alembic migrations, not create_all. The db_session fixture opens an outer transaction.
Its AsyncSession uses `join_transaction_mode="create_savepoint"`. Service commits release the
savepoint; teardown rolls back the outer transaction. Never mock the DB or commit method.
If code under test rolls back, commit factory setup first so its rows survive that savepoint.
Rollback expires ORM attributes; save ids before the rollback when needed.
To test `session_scope()`, monkeypatch `app.core.db.SessionLocal` with a savepoint `AppSession`
factory on `db_session.bind`. The worker runner test calls the real signal handlers and only reads.

For concurrency and commit visibility, use separate sessions on the test engine and
committed setup. Synchronize competing attempts with an asyncio.Barrier and a deadline.
Read the result in a fresh session. Clean up committed rows or test tables in finally.
Use QueryStats around the operation for a query budget. Exclude fixture setup.
Check the changed boundary on a migrated database, including old rows for a schema change.

## Test value

A test must fail on a plausible regression of a business rule or of a visible behavior. Name
that regression before you write the test.

- Search for tests of the same behavior first. Extend or replace them; do not add a copy.
- Test a behavior once, at the cheapest layer: pure logic without the DB, a service with
  `db_session`, a route only for the status, the validation and the envelope.
- Assert the outcome: a return value, stored state, an error key or a response. Assert a mock
  call only when the call is the contract (a publish, an external request).
- Build the data so that only the branch under test gives the result. Use exact matchers.
- A check for absence (no row, no call) also asserts a positive result.
- Use fixed data and a fixed clock. Never depend on test order, random values or real waits.
- Do not test a library, a framework default, a constant or code without a caller.

Prove that each new test can fail: break the code under test (remove the guard, flip the
condition, move the boundary by one), run the test and see it fail. Then restore the code.
A flaky test is a defect. Fix the cause; do not add retries or longer waits.

## Architecture tests

`tests/architecture/` reads the source or the model metadata. It enforces transaction
ownership, the import direction, the enqueue helpers, the model conventions, the public route
list and the log fields. `tests/architecture/test_migration_heads.py` keeps one Alembic head. These tests
are gates (`just gates`, [gates](../../references/gates.md)). Fix a new offender. A new scan
gets a self-test with bad input, so that it cannot pass because it matches nothing.

## Layout and fixtures

Mirror features under `tests/features/<domain>/`: route tests, repository tests and services/.
Core pure tests should run without requesting DB fixtures. Factories in `tests/factories/`
subclass `BaseFactory[Model]` and build minimal valid rows. `await Factory.create()` returns the
typed model. The fixture binds imported factory subclasses to the test session.
The import gate keeps shared tests independent of features. Use the temporary `probe_table`
and `ProbeFactory` for transaction tests. Put tests of real services under their feature.
Pass relationships/FKs explicitly; no speculative factory derivation framework.

Patch third-party APIs and Celery publishing. `mock_celery` prevents task `.delay()` /
`.apply_async()` from contacting Redis. AI tests use importorskip when extras are absent and
patch the async model wrapper. `tests/conftest.py` sets `ALLOW_MODEL_REQUESTS = False`, so a
real model request fails. Never call live models in CI. Workers and AI must remain
optional: CI runs core, workers and AI separately, including runtime image imports.
Routing tests use Kombu in memory. The prefork integration test starts disposable Redis 8 in
Docker and runs two jobs in the same child. Keep it separate from the local application broker.

`tests/transaction_guard.py` fails a test when application code queues a task while an
`AppSession` holds uncommitted writes of application code. Setup writes (factories, test code,
repository functions that the test calls) and a `FOR UPDATE` lock do not count. A change that is
not flushed counts, also one of the test: flush the setup. Fix the code:
queue after the commit or use `on_commit()`. `ENQUEUE_BEFORE_COMMIT_ALLOWED` lists publishers
that queue first on purpose, each with its reason. The guard sees a publish only when the
`enqueue_*` helper runs, so assert on `mock_celery` and do not patch the helper. A test that
expects a finding clears `transaction_guard.findings`.

Test observable behavior and important boundaries: transaction ownership, constraints,
serialization, out-of-range pagination, middleware 500 responses, request limits and migrations.
Avoid tests that just repeat implementation details. ty checks all modules with all extras.

`tests/conftest.py` sets `RATE_LIMIT_PER_MINUTE=0`, so a long suite never reaches the limit.
Test the limit on a `SecurityMiddleware` with a fake clock, or on a throwaway app after a
monkeypatch of `api_config`.
