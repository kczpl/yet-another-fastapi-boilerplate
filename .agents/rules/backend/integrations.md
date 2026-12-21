---
paths:
  - "app/integrations/**/*.py"
---

# Integrations

Use small vendor clients with bounded timeouts. Avoid network calls during imports.
Call blocking clients in a thread. Do not log bodies, prompts, credentials or user text.
Keep the Sentry package and the code commented until needed. See [Enable Sentry](../../../README.md#enable-sentry).
Keep prompt capture, request headers, request bodies, exception messages and frame variables disabled.
Test with local fakes.
