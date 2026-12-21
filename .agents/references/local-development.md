# Local development for agents

Read this guide before you start the app, call its API or run the tests. Run all commands
from the repository root. The `just` recipes ask for no input, and each one stops on its own.

## Set up the checkout

Run `just setup` first in each new checkout and each new git worktree, also when `.env`
exists. Run it again after a pull that changes the dependencies or `.env.example`.

- It installs all modules (`uv sync --locked --all-extras`) and creates `.env` from
  `.env.example`.
- It gives the checkout a slot N. The slot sets `COMPOSE_PROJECT_NAME` and adds N×10 to each
  port: API 8000, PostgreSQL 5432, test PostgreSQL 5433, Redis 6379.
- A new slot is free in the other worktrees and on the host. Another project on the machine
  can hold a port, so do not assume port 8000. Read the ports with `just urls`.
- A `.env` copied from another worktree carries its slot. `just setup` moves the copy to a new
  slot; the main checkout keeps its slot.
- Do not edit `SLOT`, `COMPOSE_PROJECT_NAME`, the ports or the localhost ports in
  `DATABASE_URL` and `REDIS_URL` by hand. `just setup` owns them.

`just up` and `just test` stop when another checkout uses the same slot. Run `just setup`,
then the command again.

If another project takes a port after setup, use `just down`, then `just reassign-ports`.
The command skips the current slot, busy ports and other worktrees. It preserves the previous
volumes under the old Compose project name. Use `just urls` to see the new addresses.

## Run the stack

| Command | Result |
|---|---|
| `just up` | Builds and starts api, migrate and postgres in the background. Waits until they are healthy. Prints the URLs. |
| `COMPOSE_PROFILES=workers just up` | Also starts redis, workers and cron. All services use one set of packages, by default the `ai` extra. |
| `just urls` | Prints the API, PostgreSQL and Redis addresses of this checkout. |
| `just ps` | Shows the state of the containers. |
| `just logs api` | Prints the last 200 log lines of a service and stops. Add `-f` only to follow them. |
| `just metrics` | Summarizes HTTP status counts, latency and SQL work by route in the last 1,000 API log lines. |
| `just down` | Stops all services of this checkout, also the test database and the workers. Keeps the data. |

The api container reloads on a change in `app/`. The workers do not reload: run
`docker compose restart workers` after a change. The migrate service applies the migrations
before the API starts. After you add a migration to a running stack, run `just migrate`.

## Call the API

Read the port from `just urls`. `just` loads `.env`, but your shell does not: set `API_PORT`
first.

```bash
curl -s "http://localhost:$API_PORT/ready"
curl -s "http://localhost:$API_PORT/openapi.json"
```

In development, `/docs` shows each route. See `tests/architecture/public.py` for public feature routes.

## Trace a failure

1. Read the response's `X-Request-ID` or take `slowest_request_id` from `just metrics`.
2. Run `just trace <id>` with the request ID. Use the task ID to isolate one job.
   Use `just errors` to group failures and `just worker-metrics` to see queue and publish times.
3. Check `error_key` and the stack locations. Compare `db_queries` and `db_ms` with
   `duration_ms` for the same route. A large query count can indicate an N+1 query.

## Run the checks

- `just test` starts the test database of this checkout and runs pytest. Give pytest
  arguments after it: `just test tests/core -q`. Connections to the published loopback port
  time out after five seconds. Check the port from the host if the container looks healthy.
  Stop unused stacks before running the template checks.
- `just ci` runs lint, types, complexity and the tests. Run it before a commit.
- `just agents-check` checks only the agent guidance.

## Check recovery

Run `just test -q tests/test_postgres.py tests/workers/test_prefork.py tests/test_shutdown.py`.
The tests direct a connection to an unused port, exhaust the pool, restart a disposable Redis
container and shut down Uvicorn with an open response. They leave the application stack alone.

## Remove a worktree

`git worktree remove` does not stop the containers. Before you remove a worktree, run
`just down -v` in it. This deletes the volumes of that worktree only.

## Enable Sentry

The SDK dependency and code are commented out. Even with `--all-extras`, setting
`SENTRY_DSN` alone has no effect. JSON logs and `just metrics` work without Sentry.

1. Uncomment `sentry-sdk` in `pyproject.toml` and both `SENTRY_*` fields in `app/core/config.py`.
2. Remove one comment prefix from each line in `app/integrations/sentry/client.py`.
3. Uncomment the `init_sentry` import and call in `app/main.py` and, for workers, in
   `app/workers/celery.py`. Restore the `SENTRY_DSN` reset in `tests/conftest.py`.
4. For AI cost tracking in Sentry, uncomment the `sentry_sdk` import, the
   `_emit_sentry_ai_context` call and its function definition in `app/core/agents.py`.
5. Run `uv lock`, `just setup`, `just ruff` and `just ci`. Rebuild the deployment images.

Set `SENTRY_DSN` through deployment secrets in staging or production. `SENTRY_RELEASE` is optional.
