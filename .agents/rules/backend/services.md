---
paths:
  - "app/features/*/services/**/*.py"
  - "app/services/**/*.py"
---

# Services

One class per meaningful use case under `features/<domain>/services/`, with a `call()` method.
The shared `Service` stores an `AsyncSession`. A simple function is also fine when no state or
related behavior needs grouping. Do not extract every line into its own method.

- Services call their feature's repository and enforce business invariants.
- The import gate rejects HTTP frameworks, schemas and `AsyncDb` in services. Use `AsyncSession`.
- HTTP identity/access belongs in route dependencies. Invariants that must also hold in a
  background task or another caller belong in the service, not only in HTTP checks.
- Accept already-loaded domain objects when available; avoid redundant fetches and async lazy loads.
- Return domain entities or typed results, without API envelopes or Pydantic response serialization.
- Route-facing write services commit at the end of their use case. Repositories only flush.
  For concurrent writes follow [transactions](../../references/transactions.md).
- Worker services leave commit/rollback to `session_scope()` through `run_service()`.
  Exception: a service commits early before a slow call and before it queues a follow-up task.
- Never hold a transaction open across a slow call (LLM, HTTP, S3, email). Read, commit, make
  the call, then write in a new short transaction. Use a conditional write or lock and recheck the row.
- Compose related writes under one transaction owner; don't nest committing services.
  A batch can commit after each item, so a failed item keeps the items before it. Say so.
- Send a task, an email or an event only after `await self.db.commit()`. The test guard
  (`testing.md`) rejects a task queued over uncommitted writes. A failed publish leaves the
  commit in place. If commit and publish must be atomic, introduce an outbox.
