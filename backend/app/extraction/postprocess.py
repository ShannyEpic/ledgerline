"""Normalize extractor output and verify every value against its cited page.

Nothing an LLM says is trusted on its own: each KPI's quote must be found on a page of the
document, and the number must appear in that quote. Failures don't drop the value; they
attach flags so the review UI can surface the risky ones first.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from rapidfuzz import fuzz

from app.extraction.schema import ExtractedKPI
from app.kpis import METRICS, Metric, Unit
from app.parsing import ParsedPage

SCALE = {"units": 1, "thousands": 1e3, "millions": 1e6, "billions": 1e9}
QUOTE_MATCH_THRESHOLD = 90

# Flags
CITATION_NOT_FOUND = "citation_not_found"
PAGE_CORRECTED = "page_corrected"
VALUE_NOT_IN_QUOTE = "value_not_in_quote"
INVALID_PERIOD = "invalid_period"
UNIT_MISMATCH = "unit_mismatch"
CONFLICT = "conflicting_values"
MARGIN_INCONSISTENT = "margin_inconsistent"
SUSPICIOUS_SCALE = "suspicious_scale"
PERCENT_RANGE = "percent_out_of_range"

# Below this, a company-level dollar figure almost certainly lost its "thousands"/"millions".
MIN_PLAUSIBLE_CURRENCY = 1_000


@dataclass
class NormalizedKPI:
    metric: str
    period_type: str
    period_end: date
    period_label: str
    unit: str
    currency: str | None
    value: float
    source_page: int
    source_quote: str
    citation_verified: bool = False
    flags: list[str] = field(default_factory=list)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_score(quote: str, page_text: str) -> float:
    q, p = _squash(quote), _squash(page_text)
    if not q or not p:
        return 0.0
    if q in p:
        return 100.0
    return fuzz.partial_ratio(q, p)


def _digits(x: str) -> str:
    return re.sub(r"[^\d.]", "", x)


def value_in_quote(value: float, quote: str) -> bool:
    """True if the printed number (any common formatting) appears in the quote."""
    tokens = {_digits(t).rstrip(".") for t in re.findall(r"\d[\d,]*(?:\.\d+)?", quote)}
    tokens.discard("")
    target = abs(value)
    for tok in tokens:
        try:
            if abs(float(tok) - target) <= max(1e-9, 0.0005 * target):
                return True
        except ValueError:
            continue
    return False


def locate_quote(kpi: ExtractedKPI, pages: dict[int, ParsedPage]) -> tuple[int, bool, bool]:
    """Return (page, verified, page_was_corrected)."""
    cited = pages.get(kpi.source_page)
    if cited and quote_score(kpi.source_quote, cited.text) >= QUOTE_MATCH_THRESHOLD:
        return kpi.source_page, True, False
    best_page, best = kpi.source_page, 0.0
    for num, page in pages.items():
        s = quote_score(kpi.source_quote, page.text)
        if s > best:
            best_page, best = num, s
    if best >= QUOTE_MATCH_THRESHOLD:
        return best_page, True, best_page != kpi.source_page
    return kpi.source_page, False, False


def normalize(kpis: list[ExtractedKPI], pages: list[ParsedPage]) -> list[NormalizedKPI]:
    by_num = {p.number: p for p in pages}
    out: list[NormalizedKPI] = []
    for k in kpis:
        flags: list[str] = []
        try:
            period_end = date.fromisoformat(k.period_end)
        except ValueError:
            flags.append(INVALID_PERIOD)
            continue  # a KPI without a usable period can't be placed on a timeline

        expected_unit = METRICS[Metric(k.metric)].unit
        if k.unit != expected_unit.value:
            flags.append(UNIT_MISMATCH)

        page, verified, corrected = locate_quote(k, by_num)
        if not verified:
            flags.append(CITATION_NOT_FOUND)
        if corrected:
            flags.append(PAGE_CORRECTED)
        if not value_in_quote(k.value, k.source_quote):
            flags.append(VALUE_NOT_IN_QUOTE)

        if expected_unit == Unit.CURRENCY:
            value = k.value * SCALE[k.scale]
            if 0 < abs(value) < MIN_PLAUSIBLE_CURRENCY:
                flags.append(SUSPICIOUS_SCALE)
        else:
            value = k.value
            if expected_unit == Unit.PERCENT and not -100 <= value <= 100:
                flags.append(PERCENT_RANGE)
        out.append(
            NormalizedKPI(
                metric=k.metric,
                period_type=k.period_type,
                period_end=period_end,
                period_label=k.period_label,
                unit=expected_unit.value,
                currency=(k.currency or "USD").upper()[:3]
                if expected_unit == Unit.CURRENCY else None,
                value=value,
                source_page=page,
                source_quote=k.source_quote,
                citation_verified=verified and VALUE_NOT_IN_QUOTE not in flags,
                flags=flags,
            )
        )
    _dedupe(out)
    _cross_check_margins(out)
    return out


def _dedupe(kpis: list[NormalizedKPI]) -> None:
    """Same metric + period reported twice: keep the first, flag both if they disagree."""
    seen: dict[tuple, NormalizedKPI] = {}
    drop = []
    for k in kpis:
        key = (k.metric, k.period_end, k.period_type)
        if key in seen:
            first = seen[key]
            if abs(first.value - k.value) > 1e-6 * max(1.0, abs(first.value)):
                if CONFLICT not in first.flags:
                    first.flags.append(CONFLICT)
            drop.append(k)
        else:
            seen[key] = k
    for k in drop:
        kpis.remove(k)


def _cross_check_margins(kpis: list[NormalizedKPI]) -> None:
    idx = {(k.metric, k.period_end): k for k in kpis}
    pairs = [("gross_margin_pct", "gross_profit"), ("ebitda_margin_pct", "ebitda")]
    for pct_metric, num_metric in pairs:
        for (metric, end), pct in idx.items():
            if metric != pct_metric:
                continue
            num, rev = idx.get((num_metric, end)), idx.get(("revenue", end))
            if not num or not rev or rev.value == 0:
                continue
            implied = 100 * num.value / rev.value
            if abs(implied - pct.value) > 1.0:  # more than 1 percentage point off
                pct.flags.append(MARGIN_INCONSISTENT)
