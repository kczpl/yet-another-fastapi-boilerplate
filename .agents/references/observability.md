# Diagnose a request

Filter by `app`, `env` and `version` before comparing releases. Set `VERSION` to the same
immutable identifier on every process in a deployment. The package default is `0.0.1`.
An unset `ENVIRONMENT` selects production. Local setup explicitly selects development.

1. Reproduce once. Give the request a unique, opaque `X-Request-ID`. Keep the returned ID.
2. Run `just trace <id>`. Use the matched route, status, error key, exception type and duration.
   A caller may reuse an ID. Check timestamps before you join events.
3. Run `just errors` and `just metrics`. Compare p50 and p95 on the same route, input size and load.
   Check the sample count and failure rate. The default sample is 1,000 log lines.
4. Database variants also report SQL counts, duration and the slowest statement.
   High query counts suggest repeated reads. Look at pool wait separately.
5. Add a regression test. Repeat the measurement. Record the command and limitations.

Use static event names. Never log raw URLs, input, tokens, SQL values, prompts or outputs.
Avoid IDs as metric labels. Probes skip HTTP logs. Aggregate production JSON across replicas.
