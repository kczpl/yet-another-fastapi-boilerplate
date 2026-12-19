# Rolling PostgreSQL migrations

A rolling deployment runs old and new code on the new schema at the same time. Add freely;
remove, narrow or rename only after the old code stops using it (expand, migrate, contract).

| Operation | Safe in one deployment |
|---|---|
| Add a nullable column, or a column with `server_default` | Yes |
| Create a table; create an index (`CONCURRENTLY` on a large table) | Yes |
| Widen a type (`String(50)` to `String(255)`) | Yes |
| Drop a column or a table | Only when no running code uses it |
| Rename a column or a table | No: add, backfill, switch the code, then drop |
| Set `NOT NULL` on an existing column | No: add a default, backfill, then alter |
| Narrow or change a type | No: add a new column, copy the data, then drop the old one |

`CREATE INDEX CONCURRENTLY` cannot run in a transaction. Call
`op.create_index(..., postgresql_concurrently=True)` in `with op.get_context().autocommit_block():`.
