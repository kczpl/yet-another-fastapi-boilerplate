# FastAPI service templates

## Choose the template before you start

Use the branch from the request. Otherwise choose by the requirements.

| Branch | Select when |
| --- | --- |
| `main` | HTTP, webhooks, local inference or CUDA without persistent state. Default for unspecified storage. |
| `sqlite` | One host with local data and short writes. |
| `full` | PostgreSQL, shared writes across replicas, Celery, Redis or Bedrock workers. |

In a template checkout, read the [new project guide](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/main/.agents/references/new-project.md)
or the [maintenance guide](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/main/.agents/references/template-maintenance.md)
in the local .agents/references directory.

Give an agent the repository URL, goal and destination.

> Create ../parser from https://github.com/kczpl/yet-another-fastapi-boilerplate.
> Build a stateless text parser. Follow AGENTS.md and run the checks.

The application starts without feature routes or domain tables. The optional SQLite example in
`examples/` adds `POST /api/v1/tasks` and `GET /api/v1/tasks/{task_id}`. Follow the maintenance
guide to run it with its migration in a separate directory.

## Quickstart

Install uv and just. Use Python 3.14. Run `just setup`, `just migrate`, `just urls` and `just app`.
Use `/docs` locally. Check `/up` for liveness and `/ready` for readiness. SQLite uses a local file. No database server or Docker daemon is required. The optional [Dockerfile](Dockerfile) builds a non-root image.

## SQLite

Use the standard `sqlite3` driver. Store data on one local filesystem. Run `just migrate`
before startup. Migrations use sequential SQL files and verify prior checksums. Read
[database operations](.agents/references/sqlite.md) before backup or restore.

## Build a feature

Read [AGENTS.md](AGENTS.md). Use `app/features/<domain>/` for handlers, schemas and services.
Keep only the layers you need. Register the router in `app/api/__init__.py`.
Inputs inherit RequestSchema. Unknown fields return 422. Add error keys to `app/core/errors.py`.

## Diagnose and test

Run `just metrics` for HTTP percentiles, `just errors` for failures and `just trace <id>`
with the X-Request-ID response header. See [local development](.agents/references/local-development.md).
Use `just gates` during edits. Run `just ci` for Ruff, architecture, ty, complexity and tests.
See [deployment](docs/deployment.md) before serving traffic.

## Enable Sentry

The package and code are commented. Uncomment the dependency, the SENTRY fields in
`app/core/config.py`, the client in `app/integrations/sentry/client.py`, the import and call
in `app/main.py` and the test override in `tests/conftest.py`. Run `uv lock`, `just setup`,
`just ruff` and `just ci`. Supply a DSN only in staging or production.
