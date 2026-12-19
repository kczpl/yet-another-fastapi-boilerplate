import pytest

pytest.importorskip("celery")

from app.workers.base import BaseTask
from app.workers.celery import celery, celery_config
from app.workers.registry import celery_task


@pytest.mark.parametrize(("soft", "hard"), [(0, 5), (5, 5), (6, 5), (2, 20)])
def test_bad_limits_fail_at_registration(monkeypatch, soft, hard):
    monkeypatch.setattr(celery_config, "BROKER_VISIBILITY_TIMEOUT", 20)
    with pytest.raises(ValueError, match="BROKER_VISIBILITY_TIMEOUT"):
        celery_task(name="probe", soft_time_limit=soft, time_limit=hard)


def test_tasks_define_both_limits_with_room_for_cleanup():
    celery.loader.import_default_modules()
    tasks = [
        task for task in celery.tasks.values() if isinstance(task, BaseTask) and not task.name.startswith("celery.")
    ]
    for entry in celery.conf.beat_schedule.values():
        assert entry["task"] in celery.tasks, f"Register the periodic task {entry['task']}."
    assert tasks, "Register tasks with @celery_task in the worker registry."
    for task in tasks:
        assert task.soft_time_limit is not None, f"Set soft_time_limit for {task.name}."
        assert task.time_limit is not None, f"Set time_limit for {task.name}."
        assert 0 < task.soft_time_limit < task.time_limit < celery_config.BROKER_VISIBILITY_TIMEOUT, task.name
