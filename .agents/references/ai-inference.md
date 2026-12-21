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

## Try the main example

In a [disposable example export](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/main/.agents/references/template-maintenance.md)
from `main`, run `just app`. Send `{"features":[1,0]}` to `POST /api/v1/predict`.
The fixed logistic model returns about `0.8808`. Both inputs must be in [-1, 1].

The default CPU path uses the standard library. On a compatible NVIDIA host run
`INFERENCE_DEVICE=cuda uv run --no-sync --with torch --with numpy python -m uvicorn app.main:app`
instead. Keep `python -m`: the plain `uvicorn` command cannot import the temporary packages.
The project dependencies do not change. Test the GPU path with
`INFERENCE_DEVICE=cuda uv run --no-sync --with torch --with numpy python -m pytest -q tests/features/inference -k warm`.

Each process warms the model once, runs one job and queues up to two. A full queue or a
deadline (1 s waiting, 10 s running) returns 503. Cancelling a waiter removes it. Cancelling a
running request stops the wait and keeps the slot occupied until computation ends.
