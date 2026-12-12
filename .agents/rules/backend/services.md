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
- Worker services leave commit/rollback to `session_scope()` through `run_service()`.
  Exception: a service commits early to end a read transaction before a slow call.
- Never hold a transaction open across a slow call (LLM, HTTP, S3, email). Read, commit, make
  the call, then write in a new short transaction. Lock the row and check the state again.
- Compose related writes under one transaction owner; don't nest committing services.
  A batch can commit after each item, so a failed item keeps the items before it. Say so.
- Send a task, an email or an event only after the commit. A step before the commit, and a
  worker service, register it with `on_commit(self.db, func, *args)`. The test guard
  (`testing.md`) rejects a task queued over uncommitted writes. If commit and publish must be
  atomic, introduce an outbox; `on_commit()` cannot give that guarantee.

`CreateItemService`, `ListItemsService` and `SummarizeItemService` demonstrate these boundaries.
`UpdateItemService` clears the summary when the description changes. Load the item with
`get_item_for_update` (`LockedItem` in HTTP) so a worker cannot write between the read and update.
`SummarizeItemService` shows the slow call: it commits before the model call and writes the
result only when the item did not change.
