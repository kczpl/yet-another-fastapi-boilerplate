---
paths:
  - "alembic/**"
  - "app/features/*/models.py"
  - "app/models.py"
  - "tests/migrations/**"
---

# Alembic migrations

1. Read [rolling migrations](../../references/postgres.md). Identify old values that will
   fail the new invariant. Plan the backfill, lock budget and recovery before writing DDL.
2. Run `just makemigration "description"` with the local database at head. Keep the UTC
   `YYYY_MM_DD_HHMM-<revision>_<slug>.py` name. Ruff hooks use the active development environment.
3. Review both upgrade and downgrade. Keep revisions static and independent of application
   imports. Use explicit schema="public" on table operations and both schema arguments
   on create_foreign_key. Use op.f() for an already expanded name. Keep one head.
   Rebase unpublished work on the latest head. Never change a published migration.
4. Review every drop and rename. Alembic only inspects registered public tables.
   Removing a model needs an explicit drop migration. Changing a CHECK expression under
   the same name needs a manual revision. Test invalid writes and old rows.
5. Run `just gates` and `just ci`. CI exercises upgrade, check, downgrade and upgrade
   on disposable data. Keep destructive recovery steps out of the live deployment.
   Compose runs one migration job before API and workers. Never migrate production locally.

The migration gates check functions, file names, imports, public schema arguments and heads.
The integration test compares PostgreSQL-rendered CHECK definitions on the migrated and
model tables. Equivalent expressions can render differently. Align the new model and DDL,
then test boundary values. Keep the Alembic URL and public version table in alembic/env.py.
