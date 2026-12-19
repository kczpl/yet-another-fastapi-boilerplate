from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent

from app.core.agents import ai_config, get_model, get_model_settings, get_usage_limits, log_agent_cost
from app.core.logger import log

# Example flat (single-file) agent, colocated with the feature that uses it. The
# whole module is: model constant, output model + validator, a cached Agent created on
# first use, and one async wrapper. General config lives in app/core/agents.py.
# See .agents/rules/backend/ai-agents.md for the full conventions.

MODEL = ai_config.BEDROCK_MODEL

# instructions= MUST be a static str constant (an f-string kills Bedrock caching).
# Dynamic data goes in the user prompt passed to agent.run().
SUMMARIZER_PROMPT = "Summarize the source in one paragraph. Use only facts from the source."


class TextSummary(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    summary: str = Field(min_length=1)


@lru_cache(maxsize=1)
def get_summarizer() -> Agent[None, TextSummary]:
    # Creating the provider can load AWS credentials. Do it on first use after fork.
    return Agent(
        get_model(MODEL),
        name="text-summarizer",
        output_type=TextSummary,
        instructions=SUMMARIZER_PROMPT,
        model_settings=get_model_settings(),
        retries=2,
    )


async def summarize_text(text: str) -> TextSummary:
    log.debug("text_summarization_started", chars=len(text))
    result = await get_summarizer().run(text, usage_limits=get_usage_limits())
    log_agent_cost(
        "text_summarization_completed",
        result.usage,
        result.response.model_name or MODEL,
    )
    return result.output
