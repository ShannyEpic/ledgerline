"""The standardized KPI taxonomy every report is mapped onto."""

from dataclasses import dataclass
from enum import StrEnum


class Metric(StrEnum):
    REVENUE = "revenue"
    GROSS_PROFIT = "gross_profit"
    GROSS_MARGIN_PCT = "gross_margin_pct"
    EBITDA = "ebitda"
    EBITDA_MARGIN_PCT = "ebitda_margin_pct"
    NET_INCOME = "net_income"
    OPERATING_CASH_FLOW = "operating_cash_flow"
    CAPEX = "capex"
    CASH_BALANCE = "cash_balance"
    TOTAL_DEBT = "total_debt"
    ARR = "arr"
    HEADCOUNT = "headcount"
    CUSTOMER_COUNT = "customer_count"


class Unit(StrEnum):
    CURRENCY = "currency"
    PERCENT = "percent"
    COUNT = "count"


@dataclass(frozen=True)
class MetricDef:
    metric: Metric
    label: str
    unit: Unit
    definition: str
    synonyms: tuple[str, ...]


METRICS: dict[Metric, MetricDef] = {
    d.metric: d
    for d in [
        MetricDef(Metric.REVENUE, "Revenue", Unit.CURRENCY,
                  "Total net revenue / net sales for the period.",
                  ("net revenue", "total revenue", "net sales", "sales", "turnover")),
        MetricDef(Metric.GROSS_PROFIT, "Gross Profit", Unit.CURRENCY,
                  "Revenue minus cost of goods sold.", ("gross profit", "gross margin $")),
        MetricDef(Metric.GROSS_MARGIN_PCT, "Gross Margin %", Unit.PERCENT,
                  "Gross profit as a percentage of revenue.", ("gross margin %", "gm %")),
        MetricDef(Metric.EBITDA, "EBITDA", Unit.CURRENCY,
                  "EBITDA as reported; prefer Adjusted EBITDA when both are shown.",
                  ("adjusted ebitda", "adj. ebitda", "ebitda")),
        MetricDef(Metric.EBITDA_MARGIN_PCT, "EBITDA Margin %", Unit.PERCENT,
                  "EBITDA as a percentage of revenue.", ("ebitda margin",)),
        MetricDef(Metric.NET_INCOME, "Net Income", Unit.CURRENCY,
                  "Bottom-line net income (loss).", ("net income", "net profit", "net loss")),
        MetricDef(Metric.OPERATING_CASH_FLOW, "Operating Cash Flow", Unit.CURRENCY,
                  "Cash flow from operating activities.",
                  ("cash from operations", "operating cash flow", "cfo")),
        MetricDef(Metric.CAPEX, "CapEx", Unit.CURRENCY,
                  "Capital expenditures, reported as a positive number.",
                  ("capital expenditures", "capex", "purchases of property and equipment")),
        MetricDef(Metric.CASH_BALANCE, "Cash Balance", Unit.CURRENCY,
                  "Cash and cash equivalents at period end.",
                  ("cash and cash equivalents", "cash balance", "ending cash")),
        MetricDef(Metric.TOTAL_DEBT, "Total Debt", Unit.CURRENCY,
                  "Total funded debt outstanding at period end.",
                  ("total debt", "term loan", "funded debt")),
        MetricDef(Metric.ARR, "ARR", Unit.CURRENCY,
                  "Annual recurring revenue at period end.", ("arr", "annual recurring revenue")),
        MetricDef(Metric.HEADCOUNT, "Headcount", Unit.COUNT,
                  "Full-time employees at period end.", ("headcount", "ftes", "employees")),
        MetricDef(Metric.CUSTOMER_COUNT, "Customers", Unit.COUNT,
                  "Active / paying customers at period end.",
                  ("customers", "active customers", "customer count")),
    ]
}
