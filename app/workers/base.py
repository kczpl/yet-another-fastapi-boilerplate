from time import perf_counter

from celery import Task

from app.core.logger import log
from app.core.stats import query_stats


class BaseTask(Task):
    retry_backoff = True
    retry_backoff_max = 300
    retry_jitter = True

    def before_start(self, task_id, args, kwargs):
        self.request.started_at = perf_counter()
        log.info("celery_task_started")

    def _metrics(self) -> dict[str, float]:
        stats = query_stats.get()
        fields = stats.fields() if stats else {}
        fields["duration_ms"] = round((perf_counter() - self.request.started_at) * 1000, 1)
        return fields

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        log.warning("celery_task_retry", error_type=type(exc).__name__, **self._metrics())

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        log.error(
            "celery_task_failed",
            error_type=type(exc).__name__,
            **self._metrics(),
            exc_info=exc,
        )

    def on_success(self, retval, task_id, args, kwargs):
        log.info("celery_task_completed", **self._metrics())
