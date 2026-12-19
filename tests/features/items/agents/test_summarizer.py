import pytest

pytest.importorskip("pydantic_ai")

from unittest.mock import patch

from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from app.features.items.agents.summarizer import TextSummary, get_summarizer, summarize_text


@pytest.fixture
def test_model():
    # Replace the Bedrock model factory. The real provider loads AWS credentials.
    model = TestModel(custom_output_args={"summary": " s "})
    get_summarizer.cache_clear()
    with patch("app.features.items.agents.summarizer.get_model", return_value=model):
        yield model
    get_summarizer.cache_clear()


def test_text_summary_rejects_empty_or_unused_output():
    with pytest.raises(ValidationError, match="string_too_short"):
        TextSummary(summary="  ")
    with pytest.raises(ValidationError, match="extra_forbidden"):
        TextSummary.model_validate({"summary": "ok", "keywords": ["unused"]})


async def test_summarize_text_returns_normalized_output(test_model: TestModel):
    summary = await summarize_text("long text")

    assert summary == TextSummary(summary="s")
