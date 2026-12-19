set dotenv-load

# Every recipe stops on its own and asks for no input, so an agent shell never blocks.

default:
  @just --list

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

# Load the demo data into an empty database. Safe to run again.
seed:
  uv run --no-sync python -m scripts.seed

# Run the API on the host with auto-reload
app:
  uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port ${API_PORT:-8000}

# Run Celery workers (all queues)
workers:
  uv run --no-sync celery -A app.workers.celery:celery worker --loglevel=info -Q "${WORKER_QUEUES:-default,heavy}"

# Run the Celery beat scheduler
cron:
  uv run --no-sync celery -A app.workers.celery:celery beat --loglevel=info

# Format + lint, fixing what can be fixed
ruff:
  uv run --no-sync ruff format
  uv run --no-sync ruff check --fix

# Lint without touching files (what CI runs)
lint:
  uv run --no-sync ruff format --check
  uv run --no-sync ruff check

# Type-check
types:
  uv run --no-sync ty check

# Cognitive complexity gate — limit and paths in pyproject.toml ([tool.complexipy])
complexity:
  uv run --no-sync complexipy

# Run tests (spins up the test database of this checkout)
test *flags="":
  @uv run --no-sync python scripts/dev_setup.py --check
  docker compose up postgres-test -d --wait
  uv run --no-sync pytest {{ flags }}

# Project gates without a database, in about 2 s: the wrapper bans and the guard tests.
# No noqa comment and no nested ruff config switches the bans off. Run it after each edit.
gates:
  uv run --no-sync ruff check --config pyproject.toml --select TID251,TID252,ASYNC210,ASYNC251 --ignore-noqa --no-cache --quiet
  uv run --no-sync pytest tests/architecture tests/core/test_error_registry.py tests/migrations/test_heads.py -q

ci: lint gates types complexity test

# Print the scoped rules for the files you will change. Without files, print the whole map.
rules *paths:
  @uv run --no-sync python .agents/guidance.py {{ if paths == "" { "--index" } else { "--paths " + paths } }}

# Check the agent guidance: rules, links, repository paths and recipes. `just test` also runs it.
agents-check:
  uv run --no-sync python .agents/guidance.py --check

# Check the locked dependencies for known vulnerabilities (needs network). Not part of `just ci`.
audit:
  uv export --frozen --all-extras --no-emit-project --quiet | uvx pip-audit@2.10.1 --disable-pip -r /dev/stdin

# Apply migrations
migrate:
  uv run --no-sync alembic -c alembic/alembic.ini upgrade head

# Autogenerate a migration: just makemigration "create items table"
makemigration message:
  uv run --no-sync alembic -c alembic/alembic.ini revision --autogenerate -m "{{ message }}"
