# PostgreSQL transactions

Choose the smallest operation that protects the invariant. The default PostgreSQL
isolation level is READ COMMITTED. Each statement can see a newer committed snapshot.

| Requirement | Start with |
| --- | --- |
| Counter, reservation, state transition | UPDATE with a condition and RETURNING |
| Unique creation | UNIQUE and INSERT with a specific conflict target |
| Decision from an existing row | SELECT FOR UPDATE, then recheck the state |
| Related writes | One session and one transaction owner |
| Optional part of a batch | begin_nested() and rollback to the savepoint |
| Consistent report across queries | REPEATABLE READ, read only |
| Predicate across rows | Constraint or shared lock protocol, otherwise SERIALIZABLE with retry on all participating paths |

## Conditional writes

Validate positive quantities. Enforce nonnegative stock in the table. A missing result
means that no row satisfied the predicate. Zero is a valid remaining quantity.

```python
statement = (
    update(Product)
    .where(Product.id == product_id, Product.stock >= quantity)
    .values(stock=Product.stock - quantity)
    .returning(Product.stock)
)
remaining = await db.scalar(statement)
```

A row lock protects an existing row. Acquire locks in a stable order. Refresh cached ORM
objects with populate_existing=True when locking after an earlier read. Flush intentional
changes first. Across slow calls, commit the read, compute outside the transaction and
write only if the input still matches. A version column can detect a change and reversal.

## Replay a complete operation

PostgreSQL can abort a correct transaction: 40001 (serialization failure) and 40P01
(deadlock). Retry the complete operation, not the last statement. Write the loop beside the
use case that needs it, at the outer boundary:

- Open a new session for each attempt. Read fresh state, decide, write and commit.
- Match `error.orig.sqlstate` of the DBAPIError. Make at most three attempts and wait a short
  random time between them, without an open transaction.
- Keep remote I/O and queue publishes outside the loop. Publish after the commit succeeds.
- Do not retry a lock timeout, a cancelled statement or a connection error. A connection loss
  near COMMIT can mean success.

Map only known IntegrityError cases after rollback. Match orig.sqlstate and
orig.diag.constraint_name (23505 unique, 23503 foreign key, 23514 check). Propagate
unexpected failures. Keep parameter values, exception messages and keys out of logs.

## Tenant isolation and repeated requests

Authorize the tenant first and scope every read and write. On a tenant-owned parent use
UNIQUE (tenant_id, id). On the child use a single ForeignKeyConstraint from required
(tenant_id, parent_id) to (tenant_id, id), with an explicit delete action. Test a
cross-tenant insert. See [access rules](auth-and-tenancy.md).

For nonrepeatable effects, persist a client key scoped to tenant and operation. Claim it
with INSERT ON CONFLICT DO NOTHING RETURNING in the transaction that stores the business
change, input fingerprint and result. On conflict, read the saved result in a new statement,
check access and compare the input. Reject different input with 409. Keep the record
through the retry window. A duplicate request must retain its original key. See the
[executable reservation example](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/full/examples/tests/test_concurrency.py).
It uses the SKU as the entire input for a one-unit reservation.

Commit, then publish for best effort. A failed publish leaves the write in place.
For durable delivery insert an outbox row with a stable event_id in the same transaction.
A dispatcher delivers committed rows and marks success. A crash can repeat delivery.
Deduplicate at the consumer or use the provider's idempotency key.

## Review

Identify the invariant, its constraint, the competing writer and the rollback result.
Check replay after a lost response and delivery after a crash. Verify the query plan,
the upgrade with old data and a test that fails if the protection is removed.
