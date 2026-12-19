# Add inference to a feature

Start with the model, device, memory limit, latency target and maximum input size.
For GPU work also read [CUDA](gpu-cuda.md). Install only the backend this project uses.

- Put model code beside the feature. Load once during FastAPI lifespan. Warm up before
  declaring readiness. Close resources on shutdown. No downloads or network I/O on import.
- Keep the transport thin. Validate shape and size before admission. Bound pending work and
  execution separately. Reject overload with 503. Set a queue deadline and an inference deadline.
- Run blocking work outside the event loop. A cancelled await can leave a thread or device busy.
  Hold capacity until the actual work finishes. Use a separate process if you need hard cancellation.
- Log model version, device, queue time, compute time, sizes, counts and rejection reasons.
  Keep inputs, outputs and prompts private. Never hold a database transaction during inference.
- Use a deterministic fake for CI. Test cold start, invalid input, saturation, cancellation,
  recovery and shutdown. Test the real backend separately on matching hardware.

See [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/).
