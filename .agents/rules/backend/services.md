---
paths:
  - "app/features/*/services/**/*.py"
---

# Services

Keep each use case in its feature. Start with a function. Use a class for shared state.
Services enforce business rules and return typed data. Keep FastAPI, request models and
response envelopes at the HTTP boundary. Use a repository only for persistence.
Bound slow calls. Do not keep a transaction open while waiting for an external service.
