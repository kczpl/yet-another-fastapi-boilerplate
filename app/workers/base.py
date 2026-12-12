from time import perf_counter

from celery import Task

from app.core.logger import log


class BaseTask(Task):
    retry_backoff = True
    retry_backoff_max = 300
    retry_jitter = True

    def before_start(self, task_id, args, kwargs):
        self.request.started_at = perf_counter()

    def _duration_ms(self) -> float:
        return round((perf_counter() - self.request.started_at) * 1000, 1)

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        log.error(
            "celery_task_failed",
            error_type=type(exc).__name__,
            duration_ms=self._duration_ms(),
            exc_info=exc,
        )

    def on_success(self, retval, task_id, args, kwargs):
        log.info("celery_task_completed", duration_ms=self._duration_ms())
