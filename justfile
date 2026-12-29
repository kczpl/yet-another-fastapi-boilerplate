set dotenv-load

default:
  @just --list

import 'branch.just'
import? 'maintenance/recipes.just'

# Measure startup and local ASGI requests without dev packages or extras.
bench:
  uv run --locked --isolated --no-dev python -m scripts.benchmark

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

# Project gates without a database, in about 2 s: the wrapper bans and the guard tests.
# No noqa comment and no nested ruff config switches the bans off. Run it after each edit.
gates:
  uv run --no-sync ruff check --config pyproject.toml --select TID251,TID252,ASYNC210,ASYNC251 --ignore-noqa --no-cache --quiet
  uv run --no-sync pytest tests/architecture tests/core/test_error_registry.py -q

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
