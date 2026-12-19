import pytest
from pydantic import ValidationError

from app.core.config import ApiConfig


def test_explicit_empty_cors_is_respected():
    assert ApiConfig(CORS_ORIGINS=[]).CORS_ORIGINS == []


def test_unknown_environment_is_rejected():
    with pytest.raises(ValidationError, match="ENVIRONMENT"):
        ApiConfig.model_validate({"ENVIRONMENT": "prodution"})


def test_docs_are_disabled_by_default_in_production():
    assert ApiConfig(ENVIRONMENT="production", SHOW_DOCS=None).SHOW_DOCS is False


def test_blocked_ips_accept_addresses_and_networks():
    config = ApiConfig.model_validate({"BLOCKED_IPS": ["203.0.113.7", "198.51.100.0/24", "2001:db8::/32"]})
    assert [str(network) for network in config.BLOCKED_IPS] == ["203.0.113.7/32", "198.51.100.0/24", "2001:db8::/32"]


def test_negative_rate_limit_is_rejected():
    with pytest.raises(ValidationError, match="RATE_LIMIT_PER_MINUTE"):
        ApiConfig.model_validate({"RATE_LIMIT_PER_MINUTE": -1})
