# Deployment

Operating details of the API image. The local stack is in
[local development](../.agents/references/local-development.md), the workers in
[the workers reference](../.agents/references/workers.md).

## Image

The Dockerfile has two stages. The build stage installs the locked runtime packages with uv.
The final image gets only the virtual environment, `app/` and `alembic/`: no uv, no tests and
no development tools. It runs as a non-root user. `APP_EXTRA` (`workers` or `ai`) selects an
optional extra at build time. An API that queues tasks needs `workers` too: the `enqueue_*`
helpers import Celery. An API without that extra stops at startup with `ModuleNotFoundError`.

The image does not migrate on startup. Compose runs one migration job before the API and the
workers. In other deployments, run both commands once with the release image and
the target database. Stop the rollout if either exits nonzero.

```sh
alembic -c alembic/alembic.ini upgrade head &&
  alembic -c alembic/alembic.ini current --check-heads
```

Locally use `just migrate && just check-migrations`. The readiness probe only tests connectivity.
Read [rolling migrations](../.agents/references/postgres.md) before a
migration that removes or renames.

## Probes

| Path | Checks | Use |
|---|---|---|
| `/up` | The process answers. No database call. | Liveness: restart the container on failure. |
| `/ready` | `SELECT 1` on the database. 503 on failure or timeout. | Readiness: send no requests on failure. |

Do not use `/ready` for a restart check: a database outage then restarts each process. Both
probes skip the request log and the rate limit. A failed readiness check logs
`readiness_check_failed`. The probe has a `READY_TIMEOUT` budget of one second by default,
including connection checkout. Set the load balancer timeout above this budget.

## Database budgets

The application sets timeouts when it opens a PostgreSQL connection. A zero value omits the
corresponding option. For a pooler that rejects startup options, set all these values to
zero and set limits on the database role. Alembic uses its own migration connection.

| Operation | API | Worker |
|---|---|---|
| SQL statement | `STATEMENT_TIMEOUT_MS=15000` | `WORKER_STATEMENT_TIMEOUT_MS=60000` |
| Lock acquisition | `LOCK_TIMEOUT_MS=2000` | `WORKER_LOCK_TIMEOUT_MS=5000` |
| Idle transaction | `IDLE_IN_TRANSACTION_TIMEOUT=60` seconds | Same |

Allow up to seven connections per process (pool size 5 plus 2 overflow). Budget for API
replicas, each worker child, rolling deployments and separate admin connections. Keep
POOL_SIZE positive and POOL_MAX_OVERFLOW nonnegative. POOL_TIMEOUT and CONNECT_TIMEOUT
default to 5 seconds each. They bound pool wait and connection startup separately.
The startup settings include application_name (api, worker or migrations). Alembic has
a separate MIGRATION_LOCK_TIMEOUT_MS (5000, zero to omit). It retains URL options such
as search_path. Use a direct database connection for migrations.

Keep lock timeouts shorter than statement timeouts. Review the defaults against expected
queries. `AsyncDb` returns its connection before ASGI sends the body. A streaming generator
that reads the database needs its own session for the duration of the read.

## Request logs and metrics

The API writes one `http_request` event per request that reaches the logging middleware.
Probes and CORS preflights skip it. Use `LOG_LEVEL=INFO` for a complete sample. Logs use JSON
in containers and when redirected. A development terminal gets human-readable output.

| Field | Meaning |
|---|---|
| `method`, `route`, `status_code` | Group on the matched route template. Unmatched paths and early rejections use `unmatched`. |
| `duration_ms` | Wall time through the ASGI app, including response streaming and background work. |
| `db_queries`, `db_ms` | SQL executions started and cumulative cursor time, including failed queries. Pool acquisition and commits are separate. |
| `db_pool_wait_ms` | Total connection checkout time, including pool wait, connection setup and pre-ping. |
| `db_slowest_query_ms` | Longest single cursor execution. |
| `error_key`, `error_type` | The application key on error responses and the exception class on unexpected failures. |
| `request_id` | The response's `X-Request-ID`. The API accepts 1–64 ASCII letters, digits, dots, underscores or hyphens and generates UUIDv7 otherwise. |

Use an opaque request ID. A client can reuse it. Keep IDs out of metric labels. Follow
`celery_task_enqueued` to `celery_task_completed` or `celery_task_failed` by `request_id` and
`task_id`. Each attempt logs `celery_task_started` and then completion, retry or failure if the process
survives. Task duration excludes queue wait. For a server error, `unhandled_exception`
includes the exception class and stack locations. Exception messages may contain user data.

`just metrics` reads a bounded sample of Compose logs. For saved JSON lines run
`uv run --no-sync python -m scripts.metrics < api.jsonl`. Percentiles use the nearest rank.
For retention and alerts, aggregate the JSON from every replica in the deployment's log system.

`just trace <id>` matches exact request or task IDs across API, worker and beat JSON logs.
`just errors` counts HTTP errors, readiness failures, failed tasks and failed or rejected
publishes separately. One incident can affect multiple counts. `just worker-metrics` groups
by queue and task. Percentiles use only events with the measurement. Missing values are null.

- `publish_ms` measures the producer call, including broker retries, once a publisher thread runs.
- `queue_wait_ms` measures wall time from the pre-publish signal to task start. It includes
  broker transit, any countdown and worker scheduling. Keep producer and consumer clocks in sync.
- `retry_count` starts at zero. `celery_task_retry` marks a retry, with one timing sample per attempt.
- Tasks report the same four DB fields as HTTP requests. `just metrics` and `just worker-metrics`
  include p95 checkout time and the maximum single query time.

For saved logs, run `uv run --no-sync python -m scripts.metrics workers < logs.jsonl`.
Replace `workers` with `errors`, `http` or `trace demo-42` as needed.

## Shutdown

On SIGTERM, Uvicorn stops new connections and waits for the open requests. After 25 s
(`--timeout-graceful-shutdown`), it cancels them, then the lifespan closes the database pool.
Set the stop timeout of the platform above 25 s. Kubernetes and ECS wait 30 s by default;
`docker stop` waits only 10 s (`docker stop -t 30`). The workers have their own grace period
(`WORKER_STOP_GRACE_PERIOD`).

## Proxy and client IP

The middleware reads the client IP from the ASGI scope. Uvicorn takes it from
`X-Forwarded-For` only for proxies in `FORWARDED_ALLOW_IPS` (default: loopback). Behind a
proxy, set `FORWARDED_ALLOW_IPS` to the proxy addresses or network. If you do not, all clients
share the proxy IP: one rate-limit count and one block decision for everybody. Never set
`FORWARDED_ALLOW_IPS=*` when clients can reach Uvicorn directly, because they can then forge
their IP.

## Security middleware

Small ASGI middleware classes in `app/core/security.py` replace a security package:

| Setting or limit | Behavior |
|---|---|
| Request body: 10 MiB | Checks `Content-Length` and the bytes read, also for chunked bodies. 400 or 413. |
| `RATE_LIMIT_PER_MINUTE` (default 1000, `0` disables) | Fixed window per client IP and API process. 429 with `Retry-After`. The probes are exempt. |
| `BLOCKED_IPS` (JSON list of addresses or CIDRs) | 403 for HTTP, close code 1008 for WebSocket. |
| Security headers | HSTS, `nosniff`, `X-Frame-Options: DENY`, referrer, cross-origin and permissions policies on each response. |
| Request log | One `http_request` event with the status, the duration and `X-Request-ID`. |

The rate limit lives in process memory. N API processes allow N times the limit, and a
restart clears the counts. Put strict, shared or per-route limits, WAF rules and ingress
body/time limits at the reverse proxy or load balancer. The headers have no CSP, because a
CSP blocks the CDN assets of `/docs`. Add one when the API serves no HTML.

## Access

Check identity and access in dependencies. Enforce business rules in services. See
[authentication and tenancy](../.agents/references/auth-and-tenancy.md). CORS defaults to no
origins; list the deployed frontend origins explicitly. Docs and OpenAPI are off outside
development (`SHOW_DOCS` overrides).

## AWS credentials

The AI extra uses the standard AWS SDK chain: `AWS_PROFILE`, the standard credential
variables (also session tokens) or an IAM role. For Docker, give the container the
credentials with the mechanism of your deployment. Model clients start on first use, after
the worker fork, so the API import needs no AWS credentials.
