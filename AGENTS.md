# FastAPI templates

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

## Work on this project

Python 3.14. Run `just setup` once per checkout. Read `.agents/rules/core.md` and
`.agents/rules/git.md` at session start. Use only this file and [.agents](.agents/README.md)
for agent guidance.

1. Before editing run `just rules <files>` with every target, new files and the code under test.
   Read each listed rule. Repeat after compaction.
2. Keep changes in `app/features/<domain>/`. Add only the files you use. Routes own HTTP and
   call services. Register routers in `app/api/__init__.py` and feature errors in `app/core/feature_errors.py`.
   Use `app.main.api` for overrides and OpenAPI. Serve `app.main.app`.
3. Give every route an auth dependency or a reason in `tests/architecture/public.py`.
   Mirror features in `tests/features/`. Use `uuid.uuid7` for IDs.
4. Run `just gates` after edits, `just test` for behavior and `just ci` before delivery.
   Fix the cause of failures. Never log secrets, bodies or prompts. Never call live models in CI.

## Read on demand

- [Local commands](.agents/references/local-development.md) and [diagnostics](.agents/references/observability.md)
- [Authentication and tenants](.agents/references/auth-and-tenancy.md) and [new gates](.agents/references/gates.md)
- [Inference](.agents/references/ai-inference.md) and [CUDA](.agents/references/gpu-cuda.md)
- [Performance](.agents/references/performance.md) and [deployment](.agents/references/deployment.md)


## PostgreSQL and optional workers

- Use `just up` to start the API and PostgreSQL 18 with migrations. `just down` stops them.
  `just setup` installs the extras for development. Runtime installs can omit workers and AI.
- Sessions use async SQLAlchemy with psycopg. Register models in `app/models.py`. Read
  [database rules](.agents/rules/backend/database.md). Generate and review each revision with
  `just makemigration "description"`. Read [migration rules](.agents/rules/backend/migrations.md).
  Never migrate production from a local checkout.
- HTTP services own one commit. Repositories flush only. A worker runs in `session_scope()`.
  Commit before a slow call. Publish after commit or use `on_commit()`. For concurrent writes,
  retries or tenant data, read [transactions](.agents/references/transactions.md).
- Register a task in `app/workers/registry.py` and its helper in `app/workers/enqueue.py`.
  Define retry and lost-work behavior. Read [workers](.agents/references/workers.md).
  Follow attempts with `just worker-metrics`.
- Keep optional imports isolated. See [Bedrock](.agents/rules/backend/ai-agents.md).
  Never contact a real model in tests. Database and worker settings live in `app/core/extras.py`.
