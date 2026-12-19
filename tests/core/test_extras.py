import pytest
from pydantic import ValidationError

from app.core.extras import CeleryConfig, DatabaseConfig


def test_explicit_pool_and_worker_settings_are_respected():
    database = DatabaseConfig(DATABASE_URL="postgresql://unused", POOL_MAX_OVERFLOW=0, POOL_TIMEOUT=0)
    worker = CeleryConfig(ENVIRONMENT="production", WORKER_MAX_TASKS_PER_CHILD=42)
    assert database.POOL_MAX_OVERFLOW == 0
    assert database.POOL_TIMEOUT == 0
    assert worker.WORKER_MAX_TASKS_PER_CHILD == 42


@pytest.mark.parametrize("timeout", [599, 600])
def test_visibility_timeout_must_exceed_task_limit(timeout: int):
    with pytest.raises(ValidationError, match="BROKER_VISIBILITY_TIMEOUT must exceed"):
        CeleryConfig(TASK_TIME_LIMIT=600, BROKER_VISIBILITY_TIMEOUT=timeout)
