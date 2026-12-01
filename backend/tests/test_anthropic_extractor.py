"""The Claude extractor, with the SDK client stubbed out (no network, no API key)."""

import asyncio
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.extraction.providers import AnthropicExtractor, ExtractionError
from app.extraction.schema import ExtractedKPI, ExtractionResult
from app.parsing import ParsedPage

PAGES = [ParsedPage(1, "Page 1", "Q3 2025\nNet revenue 12,450")]


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def make_extractor(monkeypatch, response) -> tuple[AnthropicExtractor, FakeMessages]:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    ex = AnthropicExtractor(Settings(llm_model="claude-opus-5-5", llm_effort="medium"))
    fake = FakeMessages(response)
    ex.client = SimpleNamespace(beta=SimpleNamespace(messages=fake))
    return ex, fake


def response(stop_reason="end_turn", parsed=None):
    return SimpleNamespace(
        stop_reason=stop_reason, parsed_output=parsed, model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=300), _request_id="req_test",
    )


RESULT = ExtractionResult(company_name="Acme", kpis=[ExtractedKPI(
    metric="revenue", period_type="quarter", period_end="2025-09-30", period_label="Q3 2025",
    value=12450, scale="thousands", unit="currency", currency="USD", source_page=1,
    source_quote="Net revenue 12,450")])


def test_request_shape_and_output(monkeypatch):
    ex, fake = make_extractor(monkeypatch, response(parsed=RESULT))
    out = asyncio.run(ex.extract(PAGES, "acme.pdf"))
    assert out.result == RESULT and out.input_tokens == 1200
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is ExtractionResult
    assert call["output_config"] == {"effort": "medium"}
    assert call["fallbacks"] == "default"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert '<page number="1"' in call["messages"][0]["content"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unusable_stop_reasons_raise(monkeypatch, stop):
    ex, _ = make_extractor(monkeypatch, response(stop_reason=stop, parsed=RESULT))
    with pytest.raises(ExtractionError):
        asyncio.run(ex.extract(PAGES, "acme.pdf"))
