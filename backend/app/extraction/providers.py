"""Extractors: Gemini and Claude (both with schema-constrained JSON output) and a regex
baseline that needs no API key."""

import calendar
import logging
import re
from datetime import date
from typing import Protocol

from app.config import Settings
from app.extraction.prompt import SYSTEM_PROMPT, render_document
from app.extraction.schema import ExtractedKPI, ExtractionOutput, ExtractionResult
from app.kpis import METRICS, Metric, Unit
from app.parsing import ParsedPage

log = logging.getLogger(__name__)


class ExtractionError(RuntimeError):
    """Permanent failure: retrying won't help. The document is marked failed."""


class TransientExtractionError(RuntimeError):
    """Rate limit, network or 5xx: the worker retries the job with backoff."""


class Extractor(Protocol):
    name: str

    async def extract(self, pages: list[ParsedPage], filename: str) -> ExtractionOutput: ...


class AnthropicExtractor:
    name = "anthropic"

    def __init__(self, settings: Settings):
        import anthropic

        self.settings = settings
        self.client = anthropic.AsyncAnthropic(max_retries=4)

    async def extract(self, pages: list[ParsedPage], filename: str) -> ExtractionOutput:
        import anthropic

        try:
            response = await self.client.beta.messages.parse(
                model=self.settings.llm_model,
                max_tokens=self.settings.llm_max_tokens,
                system=[
                    {"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}
                ],
                messages=[{"role": "user", "content": render_document(pages, filename)}],
                output_format=ExtractionResult,
                output_config={"effort": self.settings.llm_effort},
                # Server-side fallback: if a safety classifier declines, the API re-runs the
                # request on a fallback model instead of failing the job.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.BadRequestError as e:
            raise ExtractionError(f"Claude rejected the request: {e.message}") from e
        except anthropic.AuthenticationError as e:
            raise ExtractionError("ANTHROPIC_API_KEY is missing or invalid") from e
        except (anthropic.RateLimitError, anthropic.APIConnectionError):
            raise  # transient; let the worker retry the job
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                raise
            raise ExtractionError(f"Claude API error {e.status_code}: {e.message}") from e

        if response.stop_reason == "refusal":
            raise ExtractionError("Model declined to process this document")
        if response.stop_reason == "max_tokens":
            raise ExtractionError("Output hit max_tokens; raise LLM_MAX_TOKENS for long reports")
        if response.parsed_output is None:
            raise ExtractionError("Model returned no parseable output")

        log.info("extracted %s KPIs (request %s)", len(response.parsed_output.kpis),
                 response._request_id)
        return ExtractionOutput(
            result=response.parsed_output,
            extractor=self.name,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


class GeminiExtractor:
    """Google Gemini via the google-genai SDK.

    The response is constrained to the JSON schema of `ExtractionResult` and then
    validated by Pydantic, the same contract the Claude extractor uses.
    """

    name = "gemini"

    def __init__(self, settings: Settings):
        from google import genai

        if not settings.gemini_api_key:
            raise ExtractionError("GEMINI_API_KEY is not set")
        self.settings = settings
        self.client = genai.Client(api_key=settings.gemini_api_key)

    async def extract(self, pages: list[ParsedPage], filename: str) -> ExtractionOutput:
        import httpx
        from google.genai import errors, types

        try:
            response = await self.client.aio.models.generate_content(
                model=self.settings.gemini_model,
                contents=render_document(pages, filename),
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_json_schema=ExtractionResult.model_json_schema(),
                    max_output_tokens=self.settings.gemini_max_tokens,
                ),
            )
        except errors.APIError as e:
            if e.code == 429 or e.code >= 500:
                raise TransientExtractionError(f"Gemini API error {e.code}: {e.message}") from e
            if e.code in (401, 403):
                raise ExtractionError("GEMINI_API_KEY is missing or invalid") from e
            raise ExtractionError(f"Gemini API error {e.code}: {e.message}") from e
        except httpx.TransportError as e:
            raise TransientExtractionError(f"Gemini connection error: {e}") from e

        if response.prompt_feedback and response.prompt_feedback.block_reason:
            raise ExtractionError(
                f"Gemini blocked the document: {response.prompt_feedback.block_reason}")
        candidate = (response.candidates or [None])[0]
        reason = candidate.finish_reason if candidate else None
        if reason == types.FinishReason.MAX_TOKENS:
            raise ExtractionError(
                "Output hit max tokens; raise GEMINI_MAX_TOKENS for long reports")
        if reason not in (None, types.FinishReason.STOP):
            raise ExtractionError(f"Gemini stopped early: {reason}")
        try:
            result = ExtractionResult.model_validate_json(response.text or "")
        except ValueError as e:
            raise ExtractionError(f"Gemini returned output that failed validation: {e}") from e

        usage = response.usage_metadata
        log.info("extracted %s KPIs with %s", len(result.kpis), self.settings.gemini_model)
        return ExtractionOutput(
            result=result,
            extractor=self.name,
            model=response.model_version or self.settings.gemini_model,
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=((usage.candidates_token_count or 0)
                           + (usage.thoughts_token_count or 0)) if usage else None,
        )


# --------------------------------------------------------------------------------------
# Heuristic baseline
# --------------------------------------------------------------------------------------

_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_NUM = r"\(?-?\$?\s?\d[\d,]*(?:\.\d+)?\)?%?"
_SCALE_PATTERNS = [
    (re.compile(r"in\s+billions|\$\s?bn\b", re.I), "billions"),
    (re.compile(r"in\s+millions|\$\s?m{1,2}\b|\$\s?mm\b", re.I), "millions"),
    (re.compile(r"in\s+thousands|\$\s?000s?|\$\s?k\b|\(000s?\)", re.I), "thousands"),
]


def _month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _find_period(text: str) -> tuple[str, date, str] | None:
    m = re.search(r"\bQ([1-4])\s*(?:FY)?\s*'?(\d{4})\b", text)
    if m:
        q, y = int(m.group(1)), int(m.group(2))
        return "quarter", _month_end(y, q * 3), f"Q{q} {y}"
    m = re.search(
        r"(month|quarter|year|period)\s+ended\s+([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text, re.I
    )
    if m and m.group(2).lower() in _MONTHS:
        kind = {"month": "month", "quarter": "quarter", "year": "year"}.get(
            m.group(1).lower(), "quarter"
        )
        d = date(int(m.group(4)), _MONTHS[m.group(2).lower()], int(m.group(3)))
        return kind, d, m.group(0)
    m = re.search(r"\bFY\s?(\d{4})\b", text)
    if m:
        y = int(m.group(1))
        return "year", date(y, 12, 31), f"FY{y}"
    return None


def _parse_number(tok: str) -> float:
    neg = tok.startswith("(") or tok.lstrip("($ ").startswith("-")
    num = float(re.sub(r"[^\d.]", "", tok))
    return -num if neg else num


class HeuristicExtractor:
    """Label-matching baseline. Picks the first number after a known KPI label.

    It exists so the app runs without an API key and to give the eval a floor to beat.
    """

    name = "heuristic"

    async def extract(self, pages: list[ParsedPage], filename: str) -> ExtractionOutput:
        full = "\n".join(p.text for p in pages)
        period = _find_period(full)
        if period is None:
            return ExtractionOutput(result=ExtractionResult(company_name=None, kpis=[]),
                                    extractor=self.name)
        period_type, period_end, label = period
        scale = next((s for pat, s in _SCALE_PATTERNS if pat.search(full)), "units")

        # Longest synonyms first so "gross margin %" wins over "gross margin".
        labels = sorted(
            ((syn, d) for d in METRICS.values() for syn in (*d.synonyms, d.label.lower())),
            key=lambda x: -len(x[0]),
        )
        found: dict[Metric, ExtractedKPI] = {}
        for page in pages:
            for line in page.text.splitlines():
                low = line.lower().replace("\t", " ").strip()
                low = re.sub(r"^r\d+\s+", "", low)
                for syn, d in labels:
                    if d.metric in found or not low.startswith(syn):
                        continue
                    rest = low[len(syn):]
                    m = re.search(_NUM + r"(\s*(?:million|billion|thousand)\b)?", rest)
                    if not m:
                        continue
                    nums = [m.group(0)]
                    suffix = (m.group(1) or "").strip()
                    num_scale = {"million": "millions", "billion": "billions",
                                 "thousand": "thousands"}.get(suffix, scale)
                    found[d.metric] = ExtractedKPI(
                        metric=d.metric.value,
                        period_type=period_type,
                        period_end=period_end.isoformat(),
                        period_label=label,
                        value=_parse_number(re.sub(r"[a-z\s]+$", "", nums[0])),
                        scale="units" if d.unit != Unit.CURRENCY else num_scale,
                        unit=d.unit.value,
                        currency="USD" if d.unit == Unit.CURRENCY else None,
                        source_page=page.number,
                        source_quote=line.strip(),
                    )
                    break  # one metric per line
        return ExtractionOutput(
            result=ExtractionResult(company_name=None, kpis=list(found.values())),
            extractor=self.name,
        )


def get_extractor(settings: Settings, name: str | None = None) -> Extractor:
    name = name or settings.extractor
    if name == "gemini":
        return GeminiExtractor(settings)
    if name == "anthropic":
        return AnthropicExtractor(settings)
    if name == "heuristic":
        return HeuristicExtractor()
    raise ValueError(f"unknown extractor {name}")
