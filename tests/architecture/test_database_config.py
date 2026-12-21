import pytest
from pydantic import ValidationError

from app.core.extras import CeleryConfig, DatabaseConfig


@pytest.mark.parametrize("option", [{"POOL_SIZE": 0}, {"POOL_MAX_OVERFLOW": -1}, {"CONNECT_TIMEOUT": 1}])
def test_connection_limits_are_bounded(option):
    with pytest.raises(ValidationError, match=next(iter(option))):
        DatabaseConfig(**option)


@pytest.mark.parametrize(("config", "prefix"), [(DatabaseConfig, ""), (CeleryConfig, "WORKER_")])
def test_active_lock_timeout_must_expire_first(config, prefix):
    statement, lock = f"{prefix}STATEMENT_TIMEOUT_MS", f"{prefix}LOCK_TIMEOUT_MS"
    with pytest.raises(ValidationError, match="LOCK_TIMEOUT_MS"):
        config(**{statement: 100, lock: 100})
    assert getattr(config(**{statement: 0}), statement) == 0
    assert getattr(config(**{lock: 0}), lock) == 0
