from app.kpis import METRICS
from app.parsing import ParsedPage

PROMPT_VERSION = "2026-11-30.1"


def _taxonomy() -> str:
    lines = []
    for d in METRICS.values():
        lines.append(
            f"- {d.metric.value} ({d.unit.value}): {d.definition} "
            f"Often labelled: {', '.join(d.synonyms)}."
        )
    return "\n".join(lines)


SYSTEM_PROMPT = f"""You extract financial and operating KPIs from portfolio-company reports \
sent to private-equity investors (monthly/quarterly board packs, management accounts, \
lender reports, KPI workbooks).

Map what the report states onto this fixed taxonomy. Only these metrics exist:
{_taxonomy()}

How to extract:
- Record every metric in the taxonomy that the report states, for every period column it \
shows (current period, prior-year comparatives, budget columns excluded).
- Report actuals only. Skip budget, forecast, plan, and variance columns.
- `value` is the number as printed. Apply no scaling yourself; put the stated scale \
("in thousands", "$000s", "$m") in `scale`. A number in parentheses is negative.
- Percentages: `unit` = "percent", value in percentage points (34.5 for 34.5%), scale "units".
- Counts (headcount, customers): `unit` = "count", scale "units", currency null.
- `period_end` is the last calendar day of the period. Balance-sheet items (cash, debt, \
ARR, headcount, customers) use the date they are stated as of, with the period_type of \
the report.
- `source_page` is the number in the <page number="..."> tag the value came from. \
`source_quote` is copied character-for-character from that page: the row or sentence \
holding both the label and the number. Never paraphrase or reformat it.
- Do not compute metrics the report does not state (for example, do not derive a margin \
from revenue and profit). If something is ambiguous, leave it out: a reviewer checks every \
value, and a missing value costs less than a wrong one.
"""


def render_document(pages: list[ParsedPage], filename: str) -> str:
    parts = [f'<document filename="{filename}">']
    for p in pages:
        parts.append(f'<page number="{p.number}" label="{p.label}">\n{p.text}\n</page>')
    parts.append("</document>")
    parts.append(
        "Extract every taxonomy KPI from this document following the rules above."
    )
    return "\n".join(parts)
