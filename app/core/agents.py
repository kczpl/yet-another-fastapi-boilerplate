from functools import lru_cache

import boto3
from botocore.config import Config
from genai_prices import calc_price
from pydantic_ai import UsageLimits
from pydantic_ai.models.bedrock import BedrockConverseModel, BedrockModelSettings
from pydantic_ai.providers.bedrock import BedrockProvider
from pydantic_ai.usage import RunUsage

from app.core.extras import AIConfig
from app.core.logger import log

ai_config = AIConfig()

# General pydantic-ai / Bedrock configuration shared by every agent. Individual
# agents live next to the feature that uses them (e.g. app/features/items/agents/).
# See .agents/rules/backend/ai-agents.md.


@lru_cache(maxsize=1)
def _get_bedrock_provider() -> BedrockProvider:
    # lru_cache keeps one provider per process and is fork-safe (built lazily on
    # first use, after the worker has forked) — never construct one at import time.
    # boto3 blocks a thread that asyncio cannot stop, so only its own timeouts end a silent call.
    config = Config(
        connect_timeout=5,
        read_timeout=ai_config.AI_REQUEST_TIMEOUT,
        retries={"mode": "standard"},
    )
    client = boto3.client("bedrock-runtime", region_name=ai_config.BEDROCK_REGION, config=config)
    return BedrockProvider(bedrock_client=client)


@lru_cache(maxsize=8)
def get_model(model_name: str | None = None) -> BedrockConverseModel:
    return BedrockConverseModel(
        model_name=model_name or ai_config.BEDROCK_MODEL,
        provider=_get_bedrock_provider(),
    )


def get_model_settings() -> BedrockModelSettings:
    return BedrockModelSettings(
        max_tokens=ai_config.AI_MAX_TOKENS,
        bedrock_cache_instructions=True,
        bedrock_cache_tool_definitions=True,
    )


def get_usage_limits() -> UsageLimits:
    # Pass as usage_limits= to every agent.run().
    return UsageLimits(
        request_limit=ai_config.AI_REQUEST_LIMIT,
        total_tokens_limit=ai_config.AI_REQUEST_TOKEN_LIMIT,
    )


def log_agent_cost(event: str, usage: RunUsage, model_name: str, **extra: object) -> None:
    # Call after every agent.run() so there is no untracked spend. USD pricing is
    # best-effort (genai_prices may not know the model yet); token counts always log.
    log.info(
        event,
        model=model_name,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        requests=usage.requests,
        total_cost_usd=_calc_cost_usd(usage, model_name),
        **extra,
    )


def _calc_cost_usd(usage: RunUsage, model_name: str) -> float | None:
    try:
        price = calc_price(usage, model_name, provider_id="aws")
    except LookupError:
        log.debug("agent_price_unknown", model=model_name)
        return None
    return float(round(price.total_price, 6))
