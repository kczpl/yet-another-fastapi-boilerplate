import pytest

pytest.importorskip("pydantic_ai")

import asyncio
import socket

from pydantic_ai import Agent, ModelTimeoutError
from pydantic_ai.models import override_allow_model_requests

from app.core import agents


async def test_a_silent_model_ends_after_the_request_timeout(monkeypatch: pytest.MonkeyPatch):
    # The kernel accepts the connection and nothing answers, as with a hung provider.
    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setenv("AWS_ENDPOINT_URL_BEDROCK_RUNTIME", f"http://127.0.0.1:{silent.getsockname()[1]}")
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
        monkeypatch.setenv("AWS_MAX_ATTEMPTS", "1")
        monkeypatch.setattr(agents.ai_config, "AI_REQUEST_TIMEOUT", 0.1)
        agents._get_bedrock_provider.cache_clear()
        agents.get_model.cache_clear()
        try:
            with override_allow_model_requests(True), pytest.raises(ModelTimeoutError):
                async with asyncio.timeout(5):
                    await Agent(agents.get_model()).run("Hello", model_settings=agents.get_model_settings())
        finally:
            agents._get_bedrock_provider.cache_clear()
            agents.get_model.cache_clear()
