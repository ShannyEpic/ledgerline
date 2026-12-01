"""Pydantic contract for what an extractor must return.

The Anthropic extractor passes `ExtractionResult` as the structured-output schema, so the
model's response is constrained to this shape and re-validated by Pydantic on the way in.
"""

from typing import Literal

from pydantic import BaseModel, Field

MetricName = Literal[
    "revenue",
    "gross_profit",
    "gross_margin_pct",
    "ebitda",
    "ebitda_margin_pct",
    "net_income",
    "operating_cash_flow",
    "capex",
    "cash_balance",
    "total_debt",
    "arr",
    "headcount",
    "customer_count",
]


class ExtractedKPI(BaseModel):
    metric: MetricName
    period_type: Literal["month", "quarter", "year"] = Field(
        description="Length of the period the value covers "
        "(balance-sheet items: the reporting period)."
    )
    period_end: str = Field(description="Last calendar day of the period, YYYY-MM-DD.")
    period_label: str = Field(description="Period as written in the report, e.g. 'Q3 2024'.")
    value: float = Field(
        description="Number exactly as printed, before applying scale. Parenthesised = negative."
    )
    scale: Literal["units", "thousands", "millions", "billions"] = Field(
        description="Scale stated for this number (e.g. '$ in thousands'). Use 'units' for "
        "percentages and counts."
    )
    unit: Literal["currency", "percent", "count"]
    currency: str | None = Field(description="ISO 4217 code for currency values, else null.")
    source_page: int = Field(description="Page number from the <page number=...> tag.")
    source_quote: str = Field(
        description="Verbatim text copied from that page (a line or table row) containing the "
        "label and the number."
    )


class ExtractionResult(BaseModel):
    company_name: str | None = Field(description="Company name as it appears in the report.")
    kpis: list[ExtractedKPI]


class ExtractionOutput(BaseModel):
    """What an extractor hands back to the pipeline (result + bookkeeping)."""

    result: ExtractionResult
    extractor: str
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
