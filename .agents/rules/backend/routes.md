---
paths:
  - "app/api/**/*.py"
  - "app/main.py"
  - "app/features/*/*routes.py"
  - "app/features/*/dependencies.py"
  - "app/features/*/schemas.py"
---

# HTTP

- Register each router in `app/api/__init__.py`. Apply `/api/v1` once. Omit trailing slashes.
- Declare status and response model. Return `APIResponse[T]`. Add keys to `app/core/errors.py`.
  Keep exception handlers, tests and OpenAPI consistent.
- Use `RequestSchema` for body and query models. Unknown fields return 422. Bound input sizes.
  Use `T | MISSING = MISSING` for partial updates. Allow `None` only for clearable fields.
- Authenticate with a dependency. Register it in `tests/architecture/test_route_inventory.py`.
  Justify public features in `tests/architecture/public.py`. See [access](../../references/auth-and-tenancy.md).
- Routes call services. Keep blocking work out of async code. Use plain `def` for a fully synchronous handler.
  Validate input before locking or doing expensive work.
