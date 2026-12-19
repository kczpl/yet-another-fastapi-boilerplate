import ast

import pytest

from tests.architecture.source import APP_DIR, PROJECT_ROOT, imported_modules, python_files

# The bottom layers import nothing from the layers above them. app/utils may import app/core.
UPPER_LAYERS = ("app.api", "app.features", "app.integrations", "app.main", "app.models", "app.services", "app.workers")
# Shared services and integrations serve each feature, so they import no feature.
ENTRY_LAYERS = ("app.api", "app.features", "app.main", "app.models", "app.workers")
FORBIDDEN_IMPORTS = {
    "core": UPPER_LAYERS,
    "utils": UPPER_LAYERS,
    "services": ENTRY_LAYERS,
    "integrations": ENTRY_LAYERS,
    "tests": ("app.features",),
}
# Inside a feature, imports go down: routes, dependencies, services, repository, models.
HTTP_MODULES = ("routes", "dependencies", "schemas")
HTTP_IMPORTS = (
    "fastapi",
    "starlette",
    "app.core.dependencies",
    "app.core.http",
    "app.core.requests",
    "app.core.responses",
    "app.core.pagination",
)
FEATURE_FORBIDDEN = {
    "routes": ("repository",),
    "dependencies": ("routes",),
    "schemas": ("routes", "dependencies", "services", "repository"),
    "services": HTTP_MODULES,
    "agents": HTTP_MODULES,
    "repository": (*HTTP_MODULES, "services", "agents"),
    "models": (*HTTP_MODULES, "services", "agents", "repository"),
}


def _in_package(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


def _feature_part(name: str) -> str:
    name = name.removesuffix(".py")
    return "routes" if name.endswith("routes") else name


def _forbidden(path: str, module: str) -> bool:
    # path is relative to app/, for example "features/items/repository.py".
    layer, *rest = path.split("/")
    if layer in FORBIDDEN_IMPORTS:
        return any(_in_package(module, package) for package in FORBIDDEN_IMPORTS[layer])
    if layer != "features" or len(rest) < 2:
        return False
    part = _feature_part(rest[1])
    if part in {"services", "agents", "repository", "models"} and any(_in_package(module, p) for p in HTTP_IMPORTS):
        return True
    match module.split("."):
        case ["app", "features", _, target, *_]:
            return _feature_part(target) in FEATURE_FORBIDDEN.get(part, ())
        case _:
            return False


def _layer_problems(path: str, source: str) -> list[str]:
    # One problem for each import statement, also when it names several modules.
    return [
        f"{node.lineno}: {module}"
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        and (module := next((name for name in imported_modules(node) if _forbidden(path, name)), None))
    ]


@pytest.mark.parametrize(
    ("path", "source", "expected"),
    [
        ("core/config.py", "from app.features.items.models import Item", ["1: app.features.items.models"]),
        ("core/config.py", "def f():\n    import app.workers.enqueue", ["2: app.workers.enqueue"]),
        ("core/config.py", "from app import features", ["1: app.features"]),
        ("core/config.py", "import app.apiary", []),
        ("utils/time.py", "from app.core.config import settings", []),
        ("tests/core/test_db.py", "from app.features.items.models import Item", ["1: app.features.items.models"]),
        ("tests/core/test_db.py", "from tests.factories.probe import Probe", []),
        ("services/base.py", "from app.features.items import repository", ["1: app.features.items"]),
        ("integrations/sentry/client.py", "from app.workers.celery import celery", ["1: app.workers.celery"]),
        ("integrations/sentry/client.py", "from app.services.base import Service", []),
        (
            "features/items/services/create.py",
            "from app.features.items import routes",
            ["1: app.features.items.routes"],
        ),
        (
            "features/items/services/create.py",
            "import app.features.users.dependencies",
            ["1: app.features.users.dependencies"],
        ),
        (
            "features/items/agents/summarizer.py",
            "from app.features.items.ai_routes import router",
            ["1: app.features.items.ai_routes"],
        ),
        (
            "features/items/repository.py",
            "from app.features.items.services.create import CreateItem",
            ["1: app.features.items.services.create"],
        ),
        ("features/items/models.py", "from app.features.items import repository", ["1: app.features.items.repository"]),
        (
            "features/items/admin_routes.py",
            "from app.features.items import repository as repo",
            ["1: app.features.items.repository"],
        ),
        ("features/items/dependencies.py", "from app.features.items import repository", []),
        ("features/items/services/list.py", "from fastapi import Query", ["1: fastapi"]),
        (
            "features/items/services/list.py",
            "from app.core.dependencies import AsyncDb",
            ["1: app.core.dependencies"],
        ),
        (
            "features/items/services/list.py",
            "from app.features.items import admin_routes",
            ["1: app.features.items.admin_routes"],
        ),
        ("features/items/repository/read.py", "import app.features.users.services", ["1: app.features.users.services"]),
        ("features/items/models.py", "from app.features.items import schemas", ["1: app.features.items.schemas"]),
        ("features/items/services/create.py", "from app.features.items import repository", []),
        ("features/items/routes.py", "from app.features.items.services.create import CreateItem", []),
        ("workers/registry.py", "from app.features.items.services.summarize import SummarizeItemService", []),
    ],
    ids=[
        "core_imports_a_feature",
        "import_in_a_function_body",
        "package_import_of_features",
        "name_that_only_starts_like_a_layer",
        "utils_imports_core",
        "shared_test_imports_feature",
        "shared_test_imports_probe",
        "shared_service_imports_a_feature",
        "integration_imports_workers",
        "integration_imports_a_shared_service",
        "service_imports_routes",
        "service_imports_dependencies_of_another_feature",
        "agent_imports_ai_routes",
        "repository_imports_a_service",
        "model_imports_the_repository",
        "routes_skip_service",
        "dependencies_load_resource",
        "service_imports_http_framework",
        "service_imports_http_session",
        "service_imports_custom_routes",
        "repository_package_imports_service",
        "model_imports_http_schema",
        "service_imports_the_repository",
        "routes_import_a_service",
        "worker_imports_a_service",
    ],
)
def test_finds_imports_against_the_layer_direction(path: str, source: str, expected: list[str]):
    assert _layer_problems(path, source) == expected


def test_imports_follow_the_layer_direction():
    offenders = []
    for file in python_files(APP_DIR):
        relative = file.relative_to(APP_DIR).as_posix()
        offenders += [f"app/{relative}:{problem}" for problem in _layer_problems(relative, file.read_text())]
    assert offenders == [], (
        "Routes call services. Only services and resource dependencies import repositories. "
        "Keep HTTP imports in routes, dependencies and schemas. Move shared code down to core or utils."
    )


def test_shared_tests_survive_removal_of_the_example():
    root = PROJECT_ROOT / "tests"
    files = [*root.glob("*.py"), *python_files(root / "core"), *python_files(root / "workers")]
    offenders = [
        f"{file.relative_to(PROJECT_ROOT)}:{problem}"
        for file in files
        for problem in _layer_problems(file.relative_to(PROJECT_ROOT).as_posix(), file.read_text())
    ]
    assert offenders == [], "Move feature tests to tests/features/. Use probe_table for transaction tests."
