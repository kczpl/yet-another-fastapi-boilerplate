new name destination:
  uv run --no-project --python 3.14 python maintenance/export.py {{quote(name)}} {{quote(destination)}}

core-check target="":
  @bash maintenance/check.sh core {{quote(target)}}

templates:
  @bash maintenance/check.sh all

bench *flags="":
  uv run --no-sync python maintenance/benchmark.py {{flags}}
