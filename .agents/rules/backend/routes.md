---
paths:
  - "app/api/**/*.py"
  - "app/features/*/*routes.py"
  - "app/features/*/dependencies.py"
  - "app/features/*/schemas.py"
  - "app/core/pagination.py"
---

# HTTP layer

Routes live beside their feature. Use explicit full paths without trailing slashes; apply
`/api/v1` once in `app/api/__init__.py`. Declare response_model and status_code.

Use async routes. Never call blocking code directly in them. A route enqueues work through a
service that commits and then awaits an async `enqueue_*` helper (`RequestSummaryService`).

Use `RequestSchema` from `app/core/requests.py` for body and query models. The route inventory
gate rejects models that ignore unknown fields. Validate input before you lock a row.
`AsyncDb` in `app/core/dependencies.py` uses function scope. Load all data before returning.
Keep the error models in `app/core/responses.py` in sync with exception handlers and OpenAPI.

Pydantic validates request shape. A PATCH schema types each field as `T | MISSING = MISSING`
(`from pydantic import MISSING`). `model_dump()` leaves out the fields that the request does not
send. Add `| None` only to a field that the client can clear.

Feature `dependencies.py` loads resources and checks HTTP identity/access. Reuse annotated
dependencies such as `ValidItem`; pass the loaded object to services instead of fetching it
again. The import gate lets dependencies load from a repository. Routes call services.

Routes construct services with the injected `AsyncDb` session. Services themselves take a plain
`AsyncSession`, so they work in HTTP, workers and direct tests without FastAPI annotations.
Return domain objects under `{"data": result}` with optional `MESSAGES` keys. Response schemas
use `from_attributes=True` for ORM entities. Load required relationships before serialization.

Routes take `Annotated[Pagination, Query()]`, a FastAPI query parameter model.
Pagination defaults: page=1, page_size=10, max page_size=100. Return items, page, page_size,
total_count, total_pages. Preserve totals on empty out-of-range pages. Use a deterministic order
with a unique tie-breaker. For deep lists use `CursorPagination`, a composite index and one
extra row to compute `has_more`. Return `next_cursor` only when there is another page. A count query is clearer than a window count that disappears on empty pages.

`tests/architecture/test_route_inventory.py` lists each route without authentication, with the
reason. A new route gets an auth dependency (add it to `AUTH_DEPENDENCIES`) or an entry there.

The AI endpoint is registered only when its extra is installed. Keep core CRUD independent of
optional worker/model imports. CORS is configured explicitly via CORS_ORIGINS.
