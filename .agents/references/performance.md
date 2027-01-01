# Measuring performance

Use a fresh process for import and startup. Record the host, Python version, dependency set,
sample size and warmup. Compare the same route and data. Report memory, errors and latency
together. Run multiple series on one idle host. Keep profiler runs separate from timing.
Local ASGI throughput excludes sockets and real clients. Recheck a real workload before sizing.

For request data use [observability](observability.md). For model timings see [inference](ai-inference.md).
Set thresholds from repeatable measurements on the target hardware.

## Deep pages in the PostgreSQL example

After installing the `full` examples, run `just test -s tests/features/items/bench_pagination.py`.
It compares the same 25 IDs after 9,000 rows, with 5 warmup and 50 measured pairs in
alternating order. The cursor comes from a preceding page. The numbered page also returns
a total. Use cursors for scrolling large lists and numbered pages for random access.
Query counts and IDs are assertions. Timings are local observations.

## Compare two revisions

Run `just bench` on each revision. The isolated install uses the lock without extras or
development packages. Startup ends at the first successful `/up`. For each path the script
checks the first response, warms up with 100 calls and times 2,000 serial calls.

- `requests_s` measures `/up`. This probe skips request logs and the rate limit.
- `api_requests_s`, `api_p50_us` and `api_p95_us` measure a small JSON POST through an included
  router. The median and 95th percentile use microseconds. The POST includes the rate limit,
  validation, response serialization and INFO log formatting. Logs go to the null device.
  The script sets the limit for this process and checks the response status and body.
- The script registers the POST only in the benchmark process after startup. Neither path
  queries a database or calls a model. Use the same settings on both revisions.

For a routing change, measure frequently used routes at the start and end of the route list.
Check overlapping paths and HTTP methods before changing their order. A quick probe can
hide a slow route. Record before and after results for the same workload.

## Database work

On a migrated test database, compare small and large pages with the same filters. Check
the returned rows and count SQL statements inside the operation, after setup. A read per row
is an N+1 regression. Load related data in sets and keep batches bounded. For writes, preserve
the transaction boundary and verify rollback. Use a query budget in tests instead of a time
limit that depends on the CI host.
