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

See [operations](../../references/sqlite.md) for revisions, backup and recovery.
