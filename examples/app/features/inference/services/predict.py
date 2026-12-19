import asyncio
from time import perf_counter

from app.core.logger import log
from app.features.inference.model import Features, Model


class BusyError(Exception):
    pass


class Predictor:
    """One running prediction and at most two waiting requests per process."""

    def __init__(self, model: Model, *, queue_timeout: float = 1, compute_timeout: float = 10):
        self.model = model
        self.queue_timeout = queue_timeout
        self.compute_timeout = compute_timeout
        self._slot = asyncio.Lock()
        self._waiting = 0
        self._closed = False
        self._running: asyncio.Task[float] | None = None

    async def predict(self, features: Features) -> float:
        if self._closed or self._waiting >= 2:
            raise BusyError
        queued = perf_counter()
        self._waiting += 1
        try:
            async with asyncio.timeout(self.queue_timeout):
                await self._slot.acquire()
        finally:
            self._waiting -= 1

        if self._closed:
            self._slot.release()
            raise BusyError
        # The thread owns the slot until the result reaches the CPU, even if the caller leaves.
        self._running = asyncio.create_task(asyncio.to_thread(self._compute, features, queued))
        self._running.add_done_callback(self._finished)
        async with asyncio.timeout(self.compute_timeout):
            return await asyncio.shield(self._running)

    def _compute(self, features: Features, queued: float) -> float:
        start = perf_counter()
        result = self.model(features)
        log.info(
            "inference_completed",
            queue_ms=round((start - queued) * 1000, 2),
            compute_ms=round((perf_counter() - start) * 1000, 2),
        )
        return result

    def _finished(self, task: asyncio.Task[float]) -> None:
        self._running = None
        self._slot.release()
        if not task.cancelled() and (error := task.exception()):
            log.error("inference_failed", error_type=type(error).__name__)

    async def close(self) -> None:
        self._closed = True
        async with self._slot:
            return
