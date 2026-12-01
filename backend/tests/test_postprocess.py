from app.extraction.postprocess import (
    CITATION_NOT_FOUND,
    CONFLICT,
    MARGIN_INCONSISTENT,
    PAGE_CORRECTED,
    SUSPICIOUS_SCALE,
    VALUE_NOT_IN_QUOTE,
    normalize,
    value_in_quote,
)
from app.extraction.schema import ExtractedKPI
from app.parsing import ParsedPage

PAGES = [
    ParsedPage(1, "Page 1", "Acme Corp\nQ3 2025 Board Report"),
    ParsedPage(2, "Page 2", "Income Statement ($ in thousands)\nNet revenue 12,450 11,900\n"
                            "Gross profit 5,602 5,100\nGross margin % 45.0% 42.9%\n"
                            "Net income (loss) (1,204) 300"),
]


def kpi(**kw) -> ExtractedKPI:
    base = dict(metric="revenue", period_type="quarter", period_end="2025-09-30",
                period_label="Q3 2025", value=12450, scale="thousands", unit="currency",
                currency="USD", source_page=2, source_quote="Net revenue 12,450 11,900")
    base.update(kw)
    return ExtractedKPI(**base)


def test_scales_and_verifies_citation():
    [k] = normalize([kpi()], PAGES)
    assert k.value == 12_450_000
    assert k.citation_verified and k.flags == []


def test_wrong_page_is_corrected():
    [k] = normalize([kpi(source_page=1)], PAGES)
    assert k.source_page == 2
    assert PAGE_CORRECTED in k.flags and k.citation_verified


def test_fabricated_quote_is_flagged():
    [k] = normalize([kpi(source_quote="Revenue grew to 12,450 driven by pricing")], PAGES)
    assert CITATION_NOT_FOUND in k.flags and not k.citation_verified


def test_value_must_appear_in_quote():
    [k] = normalize([kpi(value=13450)], PAGES)
    assert VALUE_NOT_IN_QUOTE in k.flags and not k.citation_verified


def test_model_restating_the_scale_is_not_a_false_alarm():
    """A $000s table prints 12,450. The model may say 12450 thousands, 12.45 millions, or the
    full 12,450,000: all are the same amount, and the quote does print it."""
    for value, scale in [(12450, "thousands"), (12.45, "millions"), (12_450_000, "units"),
                         (0.01245, "billions")]:
        [k] = normalize([kpi(value=value, scale=scale)], PAGES)
        assert k.value == 12_450_000, (value, scale)
        assert VALUE_NOT_IN_QUOTE not in k.flags and k.citation_verified, (value, scale)


def test_restated_scale_with_negative_and_decimals():
    pages = [ParsedPage(1, "Page 1", "Net income (loss) $ (70,807) $ 12,752")]
    [k] = normalize([kpi(metric="net_income", value=-70.807, scale="millions", source_page=1,
                         source_quote="Net income (loss) $ (70,807) $ 12,752")], pages)
    assert k.value == -70_807_000 and k.citation_verified and k.flags == []


def test_wrong_amount_is_still_flagged_at_any_scale():
    for value, scale in [(13450, "thousands"), (13.45, "millions"), (13_450_000, "units")]:
        [k] = normalize([kpi(value=value, scale=scale)], PAGES)
        assert VALUE_NOT_IN_QUOTE in k.flags and not k.citation_verified, (value, scale)


def test_percent_and_count_are_not_rescaled():
    pages = [ParsedPage(1, "Page 1", "Gross margin % 45.0% 42.9%\nHeadcount 1,250")]
    [pct] = normalize([kpi(metric="gross_margin_pct", value=45.0, scale="units", unit="percent",
                           currency=None, source_page=1,
                           source_quote="Gross margin % 45.0% 42.9%")], pages)
    assert pct.citation_verified and pct.flags == []
    [bad] = normalize([kpi(metric="gross_margin_pct", value=0.45, scale="units", unit="percent",
                           currency=None, source_page=1,
                           source_quote="Gross margin % 45.0% 42.9%")], pages)
    assert VALUE_NOT_IN_QUOTE in bad.flags


def test_parenthesised_negative():
    assert value_in_quote(-1204, "Net income (loss) (1,204) 300")
    [k] = normalize([kpi(metric="net_income", value=-1204,
                         source_quote="Net income (loss) (1,204) 300")], PAGES)
    assert k.value == -1_204_000 and k.citation_verified


def test_conflicting_duplicates_flagged_and_collapsed():
    out = normalize([kpi(), kpi(value=11900)], PAGES)
    assert len(out) == 1 and CONFLICT in out[0].flags


def test_margin_cross_check():
    out = normalize([
        kpi(),
        kpi(metric="gross_profit", value=5602, source_quote="Gross profit 5,602 5,100"),
        kpi(metric="gross_margin_pct", value=55.0, scale="units", unit="percent", currency=None,
            source_quote="Gross margin % 45.0% 42.9%"),
    ], PAGES)
    margin = next(k for k in out if k.metric == "gross_margin_pct")
    assert MARGIN_INCONSISTENT in margin.flags


def test_invalid_period_dropped():
    assert normalize([kpi(period_end="Q3 2025")], PAGES) == []


def test_missing_scale_is_flagged():
    [k] = normalize([kpi(scale="units")], PAGES)
    assert k.value == 12_450 and SUSPICIOUS_SCALE not in k.flags  # $12,450 is plausible
    [k] = normalize([kpi(value=12.45, scale="units",
                         source_quote="Net revenue 12,450 11,900")], PAGES)
    assert SUSPICIOUS_SCALE in k.flags
