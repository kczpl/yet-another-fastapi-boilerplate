# Deployment

Use `uv sync --locked --no-dev` and start `.venv/bin/uvicorn app.main:app`. Set the bind
address and port for your network. Or build the Dockerfile and use port 8000. Allow more
than 25 seconds for container shutdown. Disable reload in production.

Set ENVIRONMENT=production. Configure CORS_ORIGINS and FORWARDED_ALLOW_IPS for your proxy.
Rate limits are per process. Keep shared limits at the edge. Add authentication before
exposing private data. Use /up for restarts and /ready for traffic. Probes skip HTTP logs.

Collect JSON from stderr and correlate by X-Request-ID. See [metrics](../.agents/references/observability.md).
Log counts, status and durations. Keep secrets, prompts and raw request data out of logs.

Mount a persistent local directory writable by user app at /app/data. In a separate job on
the same volume run `python -m scripts.storage migrate` before startup. Do not mount just
the database file. Keep WAL and shared memory with it. See [SQLite](../.agents/references/sqlite.md).
