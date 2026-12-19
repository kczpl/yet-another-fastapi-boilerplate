from app.core.feature_errors import FEATURE_ERRORS

# Error registry: short snake_case key → "api.<feature>.<key>" i18n key.
#
# Every key passed to raise_not_found / raise_bad_request / etc. must be a short
# literal registered here (never an f-string). Add feature keys in feature_errors.py.
# Enforced twice: APIException rejects unregistered keys at raise time, and
# tests/core/test_error_registry.py scans app/ for raise_* calls to catch typos in CI.
ERRORS = {
    ### General ###
    "publish_unavailable": "api.general.publish_unavailable",
    "server_error": "api.general.internal_server_error",
    "service_unavailable": "api.general.service_unavailable",
    "invalid_request_data": "api.general.invalid_request_data",
    "required_parameter_missing": "api.general.required_parameter_missing",
    "not_found": "api.general.not_found",
    "bad_request": "api.general.bad_request",
    "unauthorized": "api.general.unauthorized",
    "forbidden": "api.general.forbidden",
    "method_not_allowed": "api.general.method_not_allowed",
    "validation_error": "api.general.validation_error",
    "conflict": "api.general.conflict",
    "file_too_large": "api.general.file_too_large",
    "rate_limit_exceeded": "api.general.rate_limit_exceeded",
    "ip_blocked": "api.general.ip_blocked",
    **FEATURE_ERRORS,
}


class PublishUnavailableError(Exception):
    """The broker did not confirm publication or all publisher slots are in use."""
