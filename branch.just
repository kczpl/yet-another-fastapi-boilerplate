# Install all modules, create .env and give this checkout its own slot (ports, Compose project). Safe to run again.
setup:
  uv sync --locked --all-extras
  uv run --no-sync python scripts/dev_setup.py

# Move a stopped checkout to a free slot. Keep the old Compose volumes.
reassign-ports:
  @running=$(docker compose --profile '*' ps -q) && if [ -n "$running" ]; then echo "Stop this checkout with just down first." >&2; exit 1; fi
  uv run --no-sync python scripts/dev_setup.py --reassign

# Build and start the core stack (api + migrations + postgres) in the background and wait until it is healthy.
# Give services to start only those. COMPOSE_PROFILES=workers also starts redis, workers and cron.
up *services:
  @uv run --no-sync python scripts/dev_setup.py --check
  docker compose up -d --build --wait {{ services }}
  @just urls

# Stop all services of this checkout, also the test database and the workers profile.
# `just down -v` also deletes the volumes of this checkout (its databases).
down *flags:
  docker compose --profile '*' down {{ flags }}

# Print recent logs and stop: `just logs api`. Add -f only to follow them.
logs *args:
  docker compose logs --tail=200 {{ args }}

# Summarize HTTP and database metrics from the last N API log lines.
metrics $lines="1000":
  #!/usr/bin/env bash
  set -euo pipefail
  docker compose logs --no-log-prefix --no-color --tail="$lines" api | uv run --no-sync python -m scripts.metrics

# Group worker attempts and broker timings by task and queue.
worker-metrics $lines="1000":
  @just _events workers "$lines"

# Check the latest successful heartbeat on both queues. Exit 1 for stale or missing events.
worker-health:
  #!/usr/bin/env bash
  set -euo pipefail
  docker compose --profile workers logs --no-log-prefix --no-color --since=30m workers | uv run --no-sync python -m scripts.heartbeat

# Show a request or task across the API, workers and beat.
trace $identifier $lines="1000":
  @just _events trace "$lines" "$identifier"

# Group HTTP, worker and publication failures by frequency.
errors $lines="1000":
  @just _events errors "$lines"

_events $mode $lines $identifier="":
  #!/usr/bin/env bash
  set -euo pipefail
  docker compose --profile workers logs --no-log-prefix --no-color --tail="$lines" api workers cron | uv run --no-sync python -m scripts.metrics "$mode" -- "$identifier"

# Show the state of the containers.
ps:
  docker compose ps

# Print the URLs and ports of this checkout.
urls:
  @echo "API       http://localhost:${API_PORT:-8000}  (docs: /docs, probes: /up, /ready)"
  @echo "Postgres  localhost:${POSTGRES_PORT:-5432}  (test: ${POSTGRES_TEST_PORT:-5433})"
  @echo "Redis     localhost:${REDIS_PORT:-6379}  (workers profile)"

# Run the API on the host with auto-reload
app:
  uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port ${API_PORT:-8000}

# Run Celery workers (all queues)
workers:
  uv run --no-sync celery -A app.workers.celery:celery worker --loglevel=info -Q "${WORKER_QUEUES:-default,heavy}"

# Run the Celery beat scheduler
cron:
  uv run --no-sync celery -A app.workers.celery:celery beat --loglevel=info

# Run tests (spins up the test database of this checkout)
test *flags="":
  @uv run --no-sync python scripts/dev_setup.py --check
  docker compose up postgres-test -d --wait
  uv run --no-sync pytest {{ flags }}

# Apply migrations
migrate:
  uv run --no-sync alembic -c alembic/alembic.ini upgrade head

# Block rollout if the target database is behind the image.
check-migrations:
  uv run --no-sync alembic -c alembic/alembic.ini current --check-heads

# Autogenerate a migration: just makemigration "create items table"
makemigration message:
  uv run --no-sync alembic -c alembic/alembic.ini revision --autogenerate -m "{{ message }}"
