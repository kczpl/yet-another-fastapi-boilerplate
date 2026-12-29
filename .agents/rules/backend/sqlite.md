---
paths:
  - "app/core/storage.py"
  - "app/features/*/services/**/*.py"
  - "app/features/*/repository.py"
  - "app/features/*/*routes.py"
  - "migrations/**"
  - "scripts/storage.py"
---

# SQLite

Keep the connection on one thread. Use a sync route or send the entire service to a thread.
Read with `connection()`. Own the write in the service with `transaction()`. Keep it short.
No model or network call while the writer lock is held. Contended writes return 503.

Use `query(db, sql, values)` in a repository with bound parameters and bounded results.
It measures execution and fetch time. Direct execution in repositories fails the SQL gate.
Use STRICT tables, named checks, UUIDv7 keys, UTC timestamps and explicit foreign key
actions. Index real query patterns and child keys. Test invalid writes on a migrated file.

For list reads, assert the rows and `db_queries` on small and large pages. Fetch columns
together instead of looking up each row. Check `EXPLAIN QUERY PLAN` on a representative
test file before adding an index. Match the filters and sort order. Compare the same
inputs [before and after](../../references/performance.md).

See [operations](../../references/sqlite.md) for revisions, backup and recovery.

## Schema and writes

- Use plural snake_case tables, id for generated UUIDv7 TEXT keys, `<entity>_id` for
  references, `<event>_at` for UTC timestamps and `<field>_date` for dates. Store money in
  integer minor units with an explicit currency and scale. Give required fields NOT NULL.
- Name constraints `<table>_<rule>_check`, `<table>_<columns>_key` and `<table>_<columns>_fkey`.
  Name explicit indexes `<table>_<columns>_idx`. A full index or key starting with all
  child FK columns covers a composite reference. Test invalid writes and tenant boundaries.
- Keep one transaction per use case. Prefer UPDATE with a condition and RETURNING.
  Zero returned rows means the condition failed. Keep effects after commit. For repeated
  requests, persist the unique operation key, input fingerprint and result with the write.
- Exercise upgrades with old rows, including rollback on invalid data. Run `tests/test_schema.py`
  on the migrated file. Use independent connections for contention and visibility tests.
