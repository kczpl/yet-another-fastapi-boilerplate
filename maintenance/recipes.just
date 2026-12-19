core-check target="":
  @bash maintenance/check.sh core {{quote(target)}}

templates:
  @bash maintenance/check.sh all

bench:
  uv run --locked --isolated --no-dev python -m maintenance.benchmark
