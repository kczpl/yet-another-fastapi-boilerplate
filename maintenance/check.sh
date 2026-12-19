#!/usr/bin/env bash
set -euo pipefail

revision() {
  local ref=$1
  if ! git show-ref --verify --quiet "refs/heads/$ref"; then ref="origin/$ref"; fi
  git rev-parse --verify --end-of-options "$ref^{commit}"
}

base=$(revision main)
# New files are shared unless the application needs a separate implementation.
shared=()
while IFS= read -r -d '' path; do
  case $path in
    .env.example|.github/workflows/ci.yml|Dockerfile|AGENTS.md|README.md|docs/deployment.md|branch.just|pyproject.toml|uv.lock) continue ;;
    app/main.py|app/api/__init__.py|app/features/example/*|app/core/errors.py|app/core/dependencies.py|app/integrations/sentry/client.py) continue ;;
    tests/conftest.py|tests/architecture/public.py|tests/features/example/*|scripts/dev_setup.py|tests/scripts/test_dev_setup.py) continue ;;
    .agents/references/local-development.md|.agents/rules/backend/routes.md|.agents/rules/backend/services.md|.agents/rules/backend/testing.md|maintenance/limits.toml) continue ;;
  esac
  shared+=("$path")
done < <(git ls-tree -rz --name-only "$base")
(( ${#shared[@]} > 0 ))

if [[ $1 == core ]]; then
  target=()
  if [[ -n $2 ]]; then target+=("$(revision "$2")"); fi
  git diff --exit-code --name-status "$base" "${target[@]}" -- "${shared[@]}"
  echo "Shared files match main."
  exit
fi

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
repo=$PWD
unset SLOT COMPOSE_PROJECT_NAME API_PORT DATABASE_URL POSTGRES_PORT POSTGRES_TEST_PORT REDIS_URL REDIS_PORT UV_PROJECT_ENVIRONMENT VIRTUAL_ENV
for branch in main sqlite full; do
  ref=$(revision "$branch")
  git merge-base --is-ancestor "$base" "$ref" || { echo "Merge main into $branch."; exit 1; }
  git diff --exit-code --name-status "$base" "$ref" -- "${shared[@]}"
  (
    src="$scratch/src-$branch-$$"
    dst="$scratch/demo-$branch-$$"
    git init -q "$src"
    cd "$src"
    git fetch -q --depth=1 "$repo" "$ref"
    git checkout -q --detach FETCH_HEAD
    # Only the temporary full checkout starts services. Release them before testing the export.
    clean() {
      if [[ -f $active/docker-compose.yml && -f $active/.env ]]; then
        (cd "$active" && just down -v)
      fi
    }
    active=$src
    trap clean EXIT
    just setup
    just ci
    if [[ $branch != full ]]; then
      test ! -f docker-compose.yml
      uv run --no-sync python -c "from importlib.util import find_spec; assert not any(map(find_spec, ['psycopg', 'sqlalchemy', 'alembic', 'redis', 'celery', 'pydantic_ai']))"
    fi
    if [[ $branch == main ]]; then
      test ! -d migrations
      test ! -e app/core/storage.py
      uv run --no-sync python -c "import sys; import app.main; assert 'sqlite3' not in sys.modules"
    fi
    if [[ $branch == sqlite ]]; then test -f migrations/0001_tasks.sql; fi
    if [[ $branch == full ]]; then test -f app/workers/registry.py; fi
    clean
    active=$dst
    just new "demo-$branch" "$dst"
    cd "$dst"
    for stale in maintenance app/features/example app/features/items tests/features/example tests/features/items .agents/references/new-project.md; do
      if [[ -e $stale ]]; then echo "Remove $stale from the $branch export."; exit 1; fi
    done
    test -z "$(git remote)"
    uv run --no-sync python -c "from app.main import api; assert api.title == 'demo-$branch' and not api.openapi()['paths']"
    echo "$branch and its export passed."
  )
done
