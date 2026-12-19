# Measuring performance

Use a fresh process for import and startup. Record the host, Python version, dependency set,
sample size and warmup. Compare the same route and data. Report memory, errors and latency
together. Run multiple series on one idle host. Keep profiler runs separate from timing.
Local ASGI throughput excludes sockets and real clients. Recheck a real workload before sizing.

For request data use [observability](observability.md). For model timings see [inference](ai-inference.md).
Set thresholds from repeatable measurements on the target hardware.
