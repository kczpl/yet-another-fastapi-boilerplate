#!/usr/bin/env bash
set -euo pipefail

revision() {
  local ref=$1
  if ! git show-ref --verify --quiet "refs/heads/$ref"; then ref="origin/$ref"; fi
  git rev-parse --verify --end-of-options "$ref^{commit}"
}

base=$(revision main)
shared() {
  # Allow additions on storage branches. A rename must still report the missing file.
  git diff --exit-code --name-status --no-renames --diff-filter=MDT "$base" "$@" -- \
    .dockerignore .gitattributes .github/dependabot.yml .gitignore .python-version justfile maintenance \
    .agents/README.md .agents/guidance.py .agents/rules/{core,git}.md .agents/rules/backend/{core,integrations}.md \
    .agents/references ':(exclude).agents/references/local-development.md' \
    app/{__init__.py,api,core,features,utils} ':(exclude)app/core/errors.py' ':(exclude)app/core/dependencies.py' \
    app/integrations ':(exclude)app/integrations/sentry/client.py' \
    scripts/{benchmark,metrics}.py tests ':(exclude)tests/conftest.py' ':(exclude)tests/scripts/test_dev_setup.py'
}

if [[ $1 == core ]]; then
  if [[ -n $2 ]]; then shared "$(revision "$2")"; else shared; fi
  echo "Shared files match main."
  exit
fi

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
unset SLOT COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_PROFILES API_PORT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV PYTHONPATH
unset SQLITE_PATH SQLITE_BUSY_MS DATABASE_URL POSTGRES_PORT POSTGRES_TEST_PORT REDIS_URL REDIS_PORT
unset ENVIRONMENT CORS_ORIGINS LOG_LEVEL BEDROCK_REGION
for branch in main sqlite full; do
  ref=$(revision "$branch")
  git merge-base --is-ancestor "$base" "$ref" || { echo "Merge main into $branch."; exit 1; }
  shared "$ref"
  for mode in project examples; do
    dest="$scratch/$branch-$mode-$$"
    git init -q -b main "$dest"
    git archive "$ref" | tar -x -C "$dest"
    if [[ $mode == examples ]]; then git archive "$ref:examples" | tar -x -C "$dest"; fi
    (
      cd "$dest"
      for path in maintenance examples .agents/references/{new-project,template-maintenance}.md; do
        if [[ -e $path ]]; then echo "Unexpected export: $path"; exit 1; fi
      done
      sed '/^  # Template branches only/,$d' .github/dependabot.yml > .github/project.yml
      mv .github/project.yml .github/dependabot.yml
      if grep -q target-branch .github/dependabot.yml; then exit 1; fi
      grep -q 'package-ecosystem: uv' .github/dependabot.yml
      just setup
      if [[ $branch == full ]]; then trap 'just down -v' EXIT; fi
      just ci
      uv run --no-sync python - "$branch" "$mode" <<'PY'
import sys
from importlib.util import find_spec
from pathlib import Path
from app.main import api

branch, mode = sys.argv[1:]
assert bool(api.openapi()["paths"]) == (mode == "examples")
if branch == "full":
    import app.models
    from app.core.db import Base
    from app.workers.celery import celery
    assert bool(Base.metadata.tables) == (mode == "examples")
    celery.loader.import_default_modules()
    assert "tasks.heartbeat_default" in celery.tasks
    assert all(entry["task"] in celery.tasks for entry in celery.conf.beat_schedule.values())
else:
    assert not Path("docker-compose.yml").exists()
    assert not any(map(find_spec, ["psycopg", "sqlalchemy", "alembic", "redis", "celery", "pydantic_ai"]))
    assert Path("app/core/storage.py").exists() == (branch == "sqlite")
    assert ("sqlite3" in sys.modules) == (branch == "sqlite")
    assert bool(list(Path("migrations").glob("*.sql"))) == (branch == "sqlite" and mode == "examples")
PY
      echo "$branch $mode passed."
    )
  done
done
