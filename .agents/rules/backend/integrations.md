---
paths:
  - "app/integrations/**/*.py"
  - "app/workers/**/*.py"
---

# Integrations

Keep vendor interactions behind small functions/clients in `integrations/<vendor>/` or in a
feature's agent wrapper. Prefer async I/O; run sync SDK operations in a thread when called from
async code. Build network clients lazily after fork. Do not add an unused generic client base.

Keep the Sentry dependency and code commented out unless the project needs them.
Follow [Enable Sentry](../../../README.md#enable-sentry) to restore the integration.
With a DSN in staging or production, FastAPI and Starlette capture server exceptions and
SQLAlchemy adds spans. Celery and Pydantic AI integrations require their respective packages.
Keep prompt capture, request bodies and local variables disabled.

The event scrubber is keyword-based and best-effort, not permission to log sensitive data.
Don't log secrets, raw bodies or prompts. SDK initialization imports must not make optional
packages mandatory for core API startup.

Bedrock uses the standard AWS credential chain including session tokens and profiles. Don't
invent custom AWS credential names in application settings. See ai-agents.md for lifecycle.
