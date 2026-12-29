core-check target="":
  @bash maintenance/check.sh core {{quote(target)}}

templates:
  @bash maintenance/check.sh all
