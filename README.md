# FastAPI templates

Minimal dependencies, strict checks. Each feature follows the same structure so developers
and AI agents can add code, test it and trace failures with the same commands.

| Branch | Choose it for |
| --- | --- |
| [main](https://github.com/kczpl/yet-another-fastapi-boilerplate/tree/main) | Stateless HTTP, webhooks and local inference on CPU or CUDA. |
| [sqlite](https://github.com/kczpl/yet-another-fastapi-boilerplate/tree/sqlite) | One host, persistent local data and short writes. |
| [full](https://github.com/kczpl/yet-another-fastapi-boilerplate/tree/full) | PostgreSQL, multiple replicas, optional Celery, Redis and Bedrock. |

[Start a project](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/main/.agents/references/new-project.md)
or [run the examples](https://github.com/kczpl/yet-another-fastapi-boilerplate/blob/main/.agents/references/template-maintenance.md).
A fresh export contains no demo routes. Give an agent the repository URL, goal and destination.

## Architecture

Keep each domain in `app/features/<domain>/` and its tests in `tests/features/<domain>/`.
Routes handle HTTP, services own business rules and repositories handle storage when needed.
[AGENTS.md](AGENTS.md) maps the rules. `just gates` checks imports, route access and logging.
`just ci` runs all checks, including Ruff, ty, cognitive complexity and pytest.
Use [`just bench`](.agents/references/performance.md) to compare startup, the liveness probe and a JSON request.

## Quickstart

Use Python 3.14, uv and just. Run `just setup`, `just urls` and `just app`.
The optional [inference example](https://github.com/kczpl/yet-another-fastapi-boilerplate/tree/main/examples/app/features/inference)
runs on CPU by default. [CUDA setup](.agents/references/ai-inference.md#try-the-main-example) is opt-in.

Use `/docs` locally, `/up` for liveness and `/ready` for readiness. Check `just metrics` and
`just errors`, then follow `X-Request-ID` with `just trace <id>`.
See [local development](.agents/references/local-development.md) and [deployment](docs/deployment.md).

## Enable Sentry

Uncomment the SDK in `pyproject.toml`, settings, client, startup call and test override.
Run `uv lock`, `just setup`, `just ruff` and `just ci`. Supply a DSN only in staging or production.
