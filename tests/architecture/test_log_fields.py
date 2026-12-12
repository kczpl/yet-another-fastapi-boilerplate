import ast

import pytest

from tests.architecture.source import APP_DIR, python_files

# Log ids and counts. These fields carry secrets or personal data.
FORBIDDEN_FIELDS = {
    "api_key",
    "authorization",
    "body",
    "client_ip",
    "cookie",
    "email",
    "headers",
    "password",
    "phone",
    "prompt",
    "secret",
    "token",
}
FORBIDDEN_SUFFIXES = tuple(f"_{field}" for field in FORBIDDEN_FIELDS)
LOG_METHODS = {"bind", "log", "debug", "info", "warning", "error", "exception", "critical"}


def _is_log_call(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "bind_context"
    return (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and func.value.id == "log"
        and func.attr in LOG_METHODS
    )


def _forbidden_fields(source: str) -> list[tuple[int, str]]:
    return [
        (node.lineno, keyword.arg)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and _is_log_call(node)
        for keyword in node.keywords
        if keyword.arg and f"_{keyword.arg.lower()}".endswith(FORBIDDEN_SUFFIXES)
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('log.info("login_failed", email=email)', [(1, "email")]),
        ("bind_context(token=token)", [(1, "token")]),
        ("log.bind(access_token=value, user_email=value)", [(1, "access_token"), (1, "user_email")]),
        ('log.error("failed", request_body=data, client_ip=ip)', [(1, "request_body"), (1, "client_ip")]),
        ('log.info("usage", input_tokens=2, token_count=4)', []),
        ('log.info("login_failed", user_id=user_id)', []),
        ("send_mail(email=email)", []),
    ],
    ids=["log_call", "bind_context", "bound_fields", "request_fields", "counts", "ids_only", "not_a_log_call"],
)
def test_finds_forbidden_fields_only_in_log_calls(source: str, expected: list[tuple[int, str]]):
    assert _forbidden_fields(source) == expected


def test_logs_carry_no_secrets_or_personal_data():
    offenders = [
        f"{path.relative_to(APP_DIR)}:{line} {field}"
        for path in python_files(APP_DIR)
        for line, field in _forbidden_fields(path.read_text())
    ]
    assert offenders == [], "Log an id or a count instead of the field. Never log personal data or secrets."
