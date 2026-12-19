setup:
  uv sync --locked
  uv run --no-sync python scripts/dev_setup.py

urls:
  @echo "http://localhost:${API_PORT:-8000}  (/docs, /up, /ready)"

reassign-ports:
  uv run --no-sync python scripts/dev_setup.py --reassign

app:
  #!/usr/bin/env bash
  set -euo pipefail
  uv run --no-sync python scripts/dev_setup.py --check
  mkdir -p .logs
  uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port "${API_PORT:-8000}" 2>&1 | tee .logs/api.jsonl

metrics lines="1000":
  @just _events http "" {{quote(lines)}}

trace identifier lines="1000":
  @just _events trace {{quote(identifier)}} {{quote(lines)}}

errors lines="1000":
  @just _events errors "" {{quote(lines)}}

_events $mode $identifier $lines:
  #!/usr/bin/env bash
  set -euo pipefail
  tail -n "$lines" .logs/api.jsonl | uv run --no-sync python -m scripts.metrics "$mode" -- "$identifier"

test *flags="":
  uv run --no-sync pytest {{flags}}

migrate:
  uv run --no-sync python -m scripts.storage migrate

backup destination:
  uv run --no-sync python -m scripts.storage backup -- {{quote(destination)}}

restore source destination="":
  uv run --no-sync python -m scripts.storage restore -- {{quote(source)}} {{if destination=="" {""} else {quote(destination)}}}
