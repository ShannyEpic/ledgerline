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


def _squash_with_map(text: str) -> tuple[str, list[int]]:
    """Squashed lowercase text plus, for each of its characters, the index in `text`."""
    out, idx = [], []
    prev_space = True  # also strips leading whitespace
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space:
                out.append(" ")
                idx.append(i)
            prev_space = True
        else:
            out.append(ch.lower())
            idx.append(i)
            prev_space = False
    if out and out[-1] == " ":
        out.pop()
        idx.pop()
    return "".join(out), idx


_DASHES = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2018": "'",
                         "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def _token(raw: str) -> str:
    return raw.lower().translate(_DASHES).strip(",;:")


@dataclass(frozen=True)
class QuoteMatch:
    """Where a quote was found: character offsets into the page text and how it matched."""

    start: int
    end: int
    score: float
    method: str  # exact | wrapped | fuzzy


def _window_match(quote: str, page_text: str) -> QuoteMatch | None:
    """Smallest stretch of the page containing every word of the quote, in any order.

    PDF tables often wrap a row label around its numbers, so a model quoting the row as a
    reader sees it ("Cash used in operating activities - continuing operations (34.9) ...")
    won't match the extracted text ("Cash used in / operating activities - (34.9) ... /
    continuing operations") in order. The words must still sit close together.
    """
    q_tokens = [_token(t) for t in quote.split()]
    q_tokens = [t for t in q_tokens if t]
    if len(q_tokens) < 3:
        return None
    need: dict[str, int] = {}
    for t in q_tokens:
        need[t] = need.get(t, 0) + 1
    words = [(m.start(), m.end(), _token(m.group())) for m in re.finditer(r"\S+", page_text)]
    max_span = len(q_tokens) + max(2, len(q_tokens) // 4)

    def rank(lo: int, hi: int) -> tuple[int, int]:
        # Shortest window first; on a tie prefer one that starts and ends like the quote,
        # so a neighbouring row's words aren't pulled in.
        ends = (words[lo][2] == q_tokens[0]) + (words[hi][2] == q_tokens[-1])
        return hi - lo, -ends

    have: dict[str, int] = {}
    missing = len(need)
    best: tuple[int, int] | None = None
    left = 0
    for right, (_, _, tok) in enumerate(words):
        if tok in need:
            have[tok] = have.get(tok, 0) + 1
            if have[tok] == need[tok]:
                missing -= 1
        while missing == 0:
            if best is None or rank(left, right) < rank(*best):
                best = (left, right)
            ltok = words[left][2]
            if ltok in need:
                have[ltok] -= 1
                if have[ltok] < need[ltok]:
                    missing += 1
            left += 1
    if best is None or best[1] - best[0] + 1 > max_span:
        return None
    span = best[1] - best[0] + 1
    return QuoteMatch(words[best[0]][0], words[best[1]][1], 100.0 * len(q_tokens) / span,
                      "wrapped")


def find_quote(quote: str, page_text: str) -> QuoteMatch | None:
    """Locate `quote` on a page: exact (whitespace/case-insensitive), wrapped row, or fuzzy."""
    q = _squash(quote)
    if not q or not page_text.strip():
        return None
    squashed, idx = _squash_with_map(page_text)
    pos = squashed.find(q)
    if pos >= 0:
        return QuoteMatch(idx[pos], idx[pos + len(q) - 1] + 1, 100.0, "exact")
    wrapped = _window_match(quote, page_text)
    if wrapped:
        return wrapped
    al = fuzz.partial_ratio_alignment(q, squashed)
    if al is not None and al.score >= QUOTE_MATCH_THRESHOLD and al.dest_end > al.dest_start:
        return QuoteMatch(idx[al.dest_start], idx[al.dest_end - 1] + 1, al.score, "fuzzy")
    return None


def quote_score(quote: str, page_text: str) -> float:
    m = find_quote(quote, page_text)
    if m:
        return max(m.score, QUOTE_MATCH_THRESHOLD) if m.method == "wrapped" else m.score
    q, p = _squash(quote), _squash(page_text)
    return fuzz.partial_ratio(q, p) if q and p else 0.0


def _digits(x: str) -> str:
    return re.sub(r"[^\d.]", "", x)


def _numbers(text: str) -> set[str]:
    tokens = {_digits(t).rstrip(".") for t in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    tokens.discard("")
    return tokens


def value_in_quote(value: float, quote: str) -> bool:
    """True if the printed number (any common formatting) appears in the quote."""
    target = abs(value)
    for tok in _numbers(quote):
        try:
            if abs(float(tok) - target) <= max(1e-9, 0.0005 * target):
                return True
        except ValueError:
            continue
    return False


def value_in_quote_scaled(value: float, unit: str, quote: str) -> bool:
    """Like value_in_quote, for a stored (already scaled) value: currency figures may be
    printed in thousands, millions or billions."""
    if unit != Unit.CURRENCY.value:
        return value_in_quote(value, quote)
    return any(value_in_quote(value / f, quote) for f in SCALE.values())


def locate_quote(kpi: ExtractedKPI, pages: dict[int, ParsedPage]) -> tuple[int, bool, bool]:
    """Return (page, verified, page_was_corrected)."""
    return locate_on_pages(kpi.source_quote, kpi.source_page, pages)


def locate_on_pages(quote: str, cited_page: int, pages: dict[int, ParsedPage]
                    ) -> tuple[int, bool, bool]:
    cited = pages.get(cited_page)
    if cited and find_quote(quote, cited.text):
        return cited_page, True, False
    best_page, best = cited_page, 0.0
    for num, page in pages.items():
        m = find_quote(quote, page.text)
        if m and m.score > best:
            best_page, best = num, m.score
    if best > 0:
        return best_page, True, best_page != cited_page
    return cited_page, False, False


CITATION_FLAGS = (CITATION_NOT_FOUND, PAGE_CORRECTED, VALUE_NOT_IN_QUOTE)


def recheck_citation(quote: str, cited_page: int, value: float, unit: str, flags: list[str],
                     pages: dict[int, ParsedPage], search_other_pages: bool = True
                     ) -> tuple[int, bool, list[str]]:
    """Re-run the citation checks for a stored value.

    Returns (page, citation_verified, flags). Flags unrelated to the citation are kept.
    """
    kept = [f for f in flags if f not in CITATION_FLAGS]
    if search_other_pages:
        page, found, corrected = locate_on_pages(quote, cited_page, pages)
    else:
        cited = pages.get(cited_page)
        page, found, corrected = cited_page, bool(cited and find_quote(quote, cited.text)), False
    new = []
    if not found:
        new.append(CITATION_NOT_FOUND)
    if corrected:
        new.append(PAGE_CORRECTED)
    value_ok = value_in_quote_scaled(value, unit, quote)
    if not value_ok:
        new.append(VALUE_NOT_IN_QUOTE)
    return page, found and value_ok, new + kept


@dataclass
class Candidate:
    page: int
    label: str
    text: str
    start: int
    end: int
    has_value: bool
    score: float


def citation_candidates(quote: str, value: float, unit: str, metric: str,
                        pages: list[ParsedPage], limit: int = 6) -> list[Candidate]:
    """Lines in the document that look related to a value: they print the number, share
    words with the quote, or carry the metric's label. Ranked best first."""
    label_words = {w for syn in (*METRICS[Metric(metric)].synonyms,
                                 METRICS[Metric(metric)].label.lower())
                   for w in re.findall(r"[a-z]{3,}", syn.lower())}
    q = _squash(quote)
    out: list[Candidate] = []
    for page in pages:
        for m in re.finditer(r"[^\n]+", page.text):
            line = m.group().strip()
            if len(line) < 3:
                continue
            has_value = value_in_quote_scaled(value, unit, line)
            low = line.lower()
            label_hit = sum(1 for w in label_words if w in low)
            sim = fuzz.partial_ratio(_squash(line), q) if q else 0.0
            if not has_value and sim < 60 and not label_hit:
                continue
            score = (50 if has_value else 0) + min(label_hit, 3) * 5 + sim * 0.35
            lead = len(m.group()) - len(m.group().lstrip())
            start = m.start() + lead
            out.append(Candidate(page.number, page.label, line, start, start + len(line),
                                 has_value, round(score, 1)))
    out.sort(key=lambda c: -c.score)
    return out[:limit]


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

        if expected_unit == Unit.CURRENCY:
            value = k.value * SCALE[k.scale]
            if 0 < abs(value) < MIN_PLAUSIBLE_CURRENCY:
                flags.append(SUSPICIOUS_SCALE)
        else:
            value = k.value
            if expected_unit == Unit.PERCENT and not -100 <= value <= 100:
                flags.append(PERCENT_RANGE)
        # Check the amount we will store, not the model's split of it into value and scale:
        # a model may restate "1,356,716" in a $000s table as 1356.716 millions. Either way
        # the quote must print that amount in units, thousands, millions or billions.
        if not value_in_quote_scaled(value, expected_unit.value, k.source_quote):
            flags.append(VALUE_NOT_IN_QUOTE)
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
