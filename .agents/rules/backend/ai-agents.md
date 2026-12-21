---
paths:
  - "app/core/agents.py"
  - "app/core/extras.py"
  - "app/features/*/agents/**/*.py"
  - "tests/features/*/agents/**/*.py"
---

# Optional Pydantic AI / Bedrock

Install the `ai` extra. Each feature's `agents/` owns its output model, static prompt,
cached Agent factory, and async wrapper. Shared provider/model/settings/usage helpers live
in `app/core/agents.py`.

- Create Agent/provider/model on first use via cached factories, never at module import.
  Caching is safe for prefork only when the parent hasn't constructed the client.
  Ruff TID251 allows `BedrockConverseModel` and `BedrockProvider` only in `app/core/agents.py`.
- Standard AWS credential chain; configure BEDROCK_REGION and a BEDROCK_MODEL inference profile
  enabled for the account. `BedrockConverseModel` uses the Converse API. Check the Bedrock model
  docs before you change the model. The default EU profile of Sonnet 5.5 supports Converse on
  `bedrock-runtime`; the `bedrock-mantle` endpoint does not support Converse.
- Keep system instructions static; pass dynamic input as the user prompt or explicit deps.
- Set output_type, name, retries and usage_limits. Log token usage and best-effort cost after runs.
- `AI_REQUEST_TIMEOUT` is the boto3 read timeout. It ends an attempt that gets no data. boto3 makes up
  to three attempts, so one request can take three times as long. The soft time limit of the task caps
  the total. Do not set `request_timeout` or `timeout`: they cannot stop a blocking boto3 call.
- `UsageLimits` token limits do not stop the first request. Limit the input size in the schema.
- Return typed outputs. Validators normalize useful data and reject invalid domain results.
  Don't silently relax invariants on the final retry unless the product has a review workflow.
- ModelRetry must reach the agent loop. Handle only specific failures at the relevant boundary.
- Put tools/validators in separate modules only when the agent grows enough to benefit, and
  explicitly register them in its factory; no mandatory side-effect barrel package.
- LLM-bound background work uses the heavy queue. No live LLM calls in normal tests or CI.
- Commit the read transaction before `agent.run()`. Write the output in a new transaction and
  check again that the input did not change.
- For a batch of model calls, limit the concurrency with a semaphore and use
  `gather(return_exceptions=True)`, so one failure does not cancel the batch.

Tests validate output models and patch the async wrapper in service tests. Agent tests patch
`get_model` to return a `TestModel` and clear the cached agent. Do not build the real Bedrock
agent in a test: the provider loads AWS credentials and can query the instance metadata service.
Importing the agent module must not fetch AWS credentials or open a network connection.
