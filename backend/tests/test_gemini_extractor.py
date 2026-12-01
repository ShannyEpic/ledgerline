"""The Gemini extractor, with the SDK client stubbed out (no network, no API key)."""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import errors, types

from app.config import Settings
from app.extraction.providers import ExtractionError, GeminiExtractor, TransientExtractionError
from app.extraction.schema import ExtractedKPI, ExtractionResult
from app.parsing import ParsedPage

PAGES = [ParsedPage(1, "Page 1", "Q3 2025\nNet revenue 12,450")]

RESULT = ExtractionResult(company_name="Acme", kpis=[ExtractedKPI(
    metric="revenue", period_type="quarter", period_end="2025-09-30", period_label="Q3 2025",
    value=12450, scale="thousands", unit="currency", currency="USD", source_page=1,
    source_quote="Net revenue 12,450")])


class FakeModels:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def response(text=RESULT.model_dump_json(), finish=types.FinishReason.STOP):
    return SimpleNamespace(
        text=text, prompt_feedback=None, model_version="gemini-test",
        candidates=[SimpleNamespace(finish_reason=finish)],
        usage_metadata=SimpleNamespace(prompt_token_count=900, candidates_token_count=200,
                                       thoughts_token_count=50),
    )


def make_extractor(outcome) -> tuple[GeminiExtractor, FakeModels]:
    ex = GeminiExtractor(Settings(gemini_api_key="test", gemini_model="gemini-test"))
    fake = FakeModels(outcome)
    ex.client = SimpleNamespace(aio=SimpleNamespace(models=fake))
    return ex, fake


def test_request_shape_and_output():
    ex, fake = make_extractor(response())
    out = asyncio.run(ex.extract(PAGES, "acme.pdf"))
    assert out.result == RESULT
    assert (out.input_tokens, out.output_tokens, out.model) == (900, 250, "gemini-test")
    call = fake.calls[0]
    assert call["model"] == "gemini-test"
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_json_schema == ExtractionResult.model_json_schema()
    assert '<page number="1"' in call["contents"]


def test_missing_key_is_permanent():
    with pytest.raises(ExtractionError):
        GeminiExtractor(Settings(gemini_api_key=None))


@pytest.mark.parametrize("code", [429, 500, 503])
def test_rate_limits_and_overload_are_transient(code):
    ex, _ = make_extractor(errors.APIError(code, {"error": {"message": "busy"}}))
    with pytest.raises(TransientExtractionError):
        asyncio.run(ex.extract(PAGES, "acme.pdf"))


@pytest.mark.parametrize("outcome", [
    errors.APIError(400, {"error": {"message": "bad"}}),
    errors.APIError(404, {"error": {"message": "no such model"}}),
    response(finish=types.FinishReason.MAX_TOKENS),
    response(finish=types.FinishReason.SAFETY),
    response(text='{"kpis": [{"metric": "made_up_metric"}]}'),
])
def test_unusable_responses_are_permanent(outcome):
    ex, _ = make_extractor(outcome)
    with pytest.raises(ExtractionError):
        asyncio.run(ex.extract(PAGES, "acme.pdf"))
