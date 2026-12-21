# Rolling PostgreSQL migrations

Old and new code share a schema during rollout. Expand, backfill, switch readers and
writers, then contract after all old processes have stopped.

- Prefer a new nullable column. Check the cost of a default or type change on existing
  rows. A volatile default such as uuidv7() can rewrite a large table.
- Add a CHECK or FK with NOT VALID when a full scan would hold locks too long. Commit
  that step separately. Repair legacy rows in small resumable batches, then VALIDATE
  CONSTRAINT. For a staged CHECK, set `postgresql_not_valid=True` in the migration and
  the model. Remove the model flag when the next migration validates the constraint.
  For SET NOT NULL a validated non-null check can avoid another scan.
- Keep renames, narrowing, drops and destructive downgrades separate from expansion.
  Document data loss and the recovery plan. Test against the previous revision with
  representative old rows. Include invalid rows and specify how deployment handles them.
- Use CREATE INDEX CONCURRENTLY on busy large tables. Use
  `op.create_index(..., postgresql_concurrently=True)` in
  `with op.get_context().autocommit_block():`. This commits previous work. Keep it
  isolated and check for an invalid index after interruption.
- Inspect pg_stat_activity by application_name for api, worker and migrations.
  Review [connection budgets](../../docs/deployment.md#database-budgets).
  Avoid statement pooling for multi-statement transactions.
- Preserve fsync and synchronous commits for durable writes. Verify replication and
  failover loss limits with the deployment owner. Test restore and point-in-time recovery.
  Replication propagates accidental deletes too.

See [PostgreSQL ALTER TABLE](https://www.postgresql.org/docs/18/sql-altertable.html)
and [serialization failures](https://www.postgresql.org/docs/18/mvcc-serialization-failure-handling.html).
