---
paths:
  - "app/features/*/services/**/*.py"
  - "app/features/*/models.py"
  - "app/features/*/repository.py"
  - "app/models.py"
  - "app/core/db.py"
  - "app/core/transactions.py"
  - "app/features/*/repository/**/*.py"
  - "app/core/extras.py"
  - "app/core/dependencies.py"
  - "alembic/**"
---

# Database

PostgreSQL 18, SQLAlchemy 2 async API, psycopg3. Shared Base/engine/session factories live in
`app/core/db.py`. Each feature owns `models.py` and `repository.py`. Register models explicitly
in `app/models.py` and its `__all__` for Alembic. The model gate checks the registry.

## Models

Use a singular PascalCase class with Mapped and mapped_column. Use plural snake_case tables
and snake_case columns. Use id, `<entity>_id`, is_/has_/can_, `<event>_at`, `<field>_date` and
`<thing>_count`. Reuse Base.metadata naming. The gate checks identifiers, key defaults,
the UUID check, constraint names, duplicate index definitions and FK coverage.

- Set nullability explicitly. CHECK accepts NULL, so add NOT NULL for required values.
  Encode ranges, uniqueness, references and exclusions in the database where possible.
- Use Date for calendar days, Numeric with explicit precision and scale or integer minor
  units for money, Boolean for flags and Integer or BigInteger for bounded counters.
  Never use Float for money. Prefer typed columns to JSONB for searchable fields.
- Use String(n) for a real bound, Text for long text. Match HTTP and database limits.
- Use native `UUID(as_uuid=True)` with `default=uuid.uuid7` and `server_default=text("uuidv7()")`
  for generated primary keys. Require this check even with both defaults.
  `CheckConstraint("uuid_extract_version(id) IS NOT DISTINCT FROM 7", name="id_version")`
  Some UUID variants return NULL.
- Timezone-aware timestamps; Python `utc_now` defaults plus matching `server_default=text("now()")`.
  ORM `onupdate=utc_now` applies to ORM updates; raw SQL callers set updated_at explicitly.
- Use String and `CheckConstraint(..., name="status")` for a status column. Keep the allowed
  values in the model. Test invalid writes against the migrated database.
- Explicit public schema. Naming conventions produce `{table}_pkey`, `{table}_{column}_key`,
  `{table}_{column}_fkey`, `{table}_{constraint}_check`, `{table}_{column}_idx`.
  SQLAlchemy uses the database column names in order, even when Python uses aliases.
  Prefer generated index names. For a clearer name, use `{table}_{description}_idx` in snake_case.
- Match server defaults, constraints and indexes between models and migrations so `alembic check`
  stays clean. Declare indexes used by real queries in metadata too; don't hide them from autogenerate.
- Index real queries. Use selectivity and the query plan to choose partial indexes.
  Cover each FK with a primary key, unique key or full B-tree whose leading columns are
  all the FK columns. One composite FK needs one such index. Specify ondelete explicitly.
- For relationships inside one tenant, use a composite FK. See [transactions](../../references/transactions.md).
  Always bind query parameters.

## Transactions and queries

Repositories query, write and flush. The gates reject transaction control and imports of
session factories or transaction owners in repositories.
Route-facing services commit their use case. Worker services use the runner's `session_scope()`.
Never add a commit flag to repositories.
`SessionLocal` builds `AppSession`. It runs the `on_commit()` callbacks in order after a
successful `await db.commit()`. Each other end of the transaction drops them. A failed callback
raises and skips the rest, but the commit stays. Register a callback after a write, in the open
transaction. `on_commit()` refuses a session without a transaction, an `async with db.begin()`
block and a savepoint (`begin_nested()`). A callback that queries opens a new transaction.
Load relationships explicitly to avoid N+1 and MissingGreenlet errors. Never share AsyncSession
across concurrent tasks; each concurrent unit of work needs its own session.

An open transaction holds a pool connection. Commit before a slow call (LLM, HTTP, S3), then
write in a new short transaction. A slow provider otherwise empties the pool of the process.
`IDLE_IN_TRANSACTION_TIMEOUT` (default 60 s) makes PostgreSQL end such a session, also in
development. For SQL and lock limits or PgBouncer see [deployment](../../../docs/deployment.md#database-budgets).

Numbered pages keep totals with a separate count. Cursor pages fetch one extra row. Two queries
at READ COMMITTED may observe concurrent writes; choose stronger snapshot semantics only when
product requirements demand them.

Prefer one conditional UPDATE with RETURNING for counters, claims and state changes.
Use the [transaction guide](../../references/transactions.md) for locking, retries,
idempotency, external effects and the review checklist. Lock rows in a consistent order.

For user search, use `column.icontains(value, autoescape=True)` or `istartswith(...)`. Never
build `ilike(f"%{value}%")`: `%` and `_` in the input then act as wildcards.

Read [migration rules](migrations.md) when changing a model or the database schema.
