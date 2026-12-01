"""Generate synthetic portfolio-company reports with exact ground-truth labels.

    python -m eval.generate_samples --out eval/data/synthetic

Three layouts with traps a naive parser falls into:
  * board_pack  (PDF)  - P&L table in $000s with Actual / Prior Year / Budget columns,
                          balance sheet, operating KPIs.
  * kpi_workbook (XLSX) - three monthly columns across P&L / Balance Sheet / KPI sheets.
  * lender_letter (PDF) - figures embedded in prose, stated in $ millions.

These are synthetic test fixtures for development and CI. They are not a substitute for
hand-labeled real reports (see eval/README.md).
"""

import argparse
import calendar
import json
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

COMPANIES = [
    ("Northwind Logistics", "Logistics", 48_000_000),
    ("Cobalt Health Systems", "Healthcare IT", 31_000_000),
    ("Brightline Dental Partners", "Healthcare Services", 62_000_000),
    ("Summit Packaging Co.", "Industrials", 95_000_000),
    ("Ferro Analytics", "Software", 18_000_000),
    ("Harbor Pet Brands", "Consumer", 54_000_000),
]


def month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


@dataclass
class Period:
    end: date
    revenue: float
    gross_profit: float
    ebitda: float
    net_income: float
    ocf: float
    capex: float
    cash: float
    debt: float
    headcount: int
    customers: int
    arr: float | None

    @property
    def gm(self) -> float:
        return round(100 * self.gross_profit / self.revenue, 1)

    @property
    def em(self) -> float:
        return round(100 * self.ebitda / self.revenue, 1)


def make_period(rng: random.Random, annual_rev: float, end: date, months: int,
                is_saas: bool) -> Period:
    rev = round(annual_rev * months / 12 * rng.uniform(0.85, 1.15), -3)
    gp = round(rev * rng.uniform(0.32, 0.78), -3)
    ebitda = round(rev * rng.uniform(0.06, 0.28), -3)
    ni = round(ebitda * rng.uniform(-0.4, 0.55), -3)
    return Period(
        end=end, revenue=rev, gross_profit=gp, ebitda=ebitda, net_income=ni,
        ocf=round(ebitda * rng.uniform(0.6, 1.1), -3),
        capex=round(rev * rng.uniform(0.01, 0.06), -3),
        cash=round(annual_rev * rng.uniform(0.05, 0.25), -3),
        debt=round(annual_rev * rng.uniform(0.8, 2.5), -3),
        headcount=int(annual_rev / rng.uniform(150_000, 400_000)),
        customers=rng.randint(40, 4000),
        arr=round(annual_rev * rng.uniform(0.9, 1.2), -3) if is_saas else None,
    )


def labels_for(p: Period, flows: bool = True, balances: bool = True) -> list[dict]:
    out = []
    end = p.end.isoformat()
    if flows:
        out += [
            {"metric": "revenue", "period_end": end, "value": p.revenue},
            {"metric": "gross_profit", "period_end": end, "value": p.gross_profit},
            {"metric": "gross_margin_pct", "period_end": end, "value": p.gm},
            {"metric": "ebitda", "period_end": end, "value": p.ebitda},
            {"metric": "ebitda_margin_pct", "period_end": end, "value": p.em},
            {"metric": "net_income", "period_end": end, "value": p.net_income},
            {"metric": "operating_cash_flow", "period_end": end, "value": p.ocf},
            {"metric": "capex", "period_end": end, "value": p.capex},
        ]
    if balances:
        out += [
            {"metric": "cash_balance", "period_end": end, "value": p.cash},
            {"metric": "total_debt", "period_end": end, "value": p.debt},
            {"metric": "headcount", "period_end": end, "value": p.headcount},
            {"metric": "customer_count", "period_end": end, "value": p.customers},
        ]
        if p.arr is not None:
            out.append({"metric": "arr", "period_end": end, "value": p.arr})
    return out


def k(x: float) -> str:
    """Format a dollar amount in thousands, parentheses for negatives."""
    v = round(x / 1000)
    return f"({abs(v):,})" if v < 0 else f"{v:,}"


# ---------------------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------------------

def board_pack_pdf(path: Path, company: str, q: int, year: int, cur: Period, py: Period,
                   rng: random.Random) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    styles = getSampleStyleSheet()
    budget = {f: getattr(cur, f) * rng.uniform(0.9, 1.1) for f in
              ("revenue", "gross_profit", "ebitda", "net_income")}
    story = [
        Paragraph(f"{company}", styles["Title"]),
        Paragraph(f"Q{q} {year} Board Report - Confidential", styles["Heading2"]),
        Paragraph(f"For the quarter ended {cur.end.strftime('%B')} {cur.end.day}, {year}. "
                  "Prepared by management for the Board of Directors.", styles["Normal"]),
        Spacer(1, 12),
        Paragraph("Highlights", styles["Heading3"]),
        Paragraph("The quarter reflected continued execution against the value creation plan, "
                  "with pricing initiatives and procurement savings partially offset by "
                  "wage inflation.", styles["Normal"]),
        PageBreak(),
        Paragraph("Income Statement ($ in thousands)", styles["Heading2"]),
    ]
    rows = [
        ["", f"Q{q} {year} Actual", f"Q{q} {year} Budget", f"Q{q} {year - 1} Actual"],
        ["Net revenue", k(cur.revenue), k(budget["revenue"]), k(py.revenue)],
        ["Gross profit", k(cur.gross_profit), k(budget["gross_profit"]), k(py.gross_profit)],
        ["Gross margin %", f"{cur.gm:.1f}%",
         f"{100 * budget['gross_profit'] / budget['revenue']:.1f}%", f"{py.gm:.1f}%"],
        ["Adjusted EBITDA", k(cur.ebitda), k(budget["ebitda"]), k(py.ebitda)],
        ["EBITDA margin %", f"{cur.em:.1f}%", f"{100 * budget['ebitda'] / budget['revenue']:.1f}%",
         f"{py.em:.1f}%"],
        ["Net income (loss)", k(cur.net_income), k(budget["net_income"]), k(py.net_income)],
    ]
    t = Table(rows, hAlign="LEFT")
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                           ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    story += [t, Spacer(1, 16), Paragraph("Cash Flow ($ in thousands)", styles["Heading2"])]
    cf = Table([["", f"Q{q} {year}", f"Q{q} {year - 1}"],
                ["Cash from operations", k(cur.ocf), k(py.ocf)],
                ["Capital expenditures", k(cur.capex), k(py.capex)]], hAlign="LEFT")
    cf.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey)]))
    story += [cf, PageBreak(), Paragraph("Balance Sheet & Operating KPIs", styles["Heading2"]),
              Paragraph(f"As of {cur.end.strftime('%B')} {cur.end.day}, {year} "
                        "($ in thousands unless noted)", styles["Normal"]), Spacer(1, 8)]
    kp = [["Cash and cash equivalents", k(cur.cash)], ["Total debt", k(cur.debt)],
          ["Headcount (FTEs)", f"{cur.headcount:,}"], ["Active customers", f"{cur.customers:,}"]]
    if cur.arr is not None:
        kp.append(["ARR", k(cur.arr)])
    kt = Table(kp, hAlign="LEFT")
    kt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey)]))
    story.append(kt)
    SimpleDocTemplate(str(path), pagesize=letter).build(story)


def kpi_workbook_xlsx(path: Path, company: str, periods: list[Period]) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws.append([company, "Monthly Management Accounts"])
    ws.append(["USD $000s"])
    ws.append([])
    ws.append(["Line item", *[p.end for p in periods]])
    for label, f in [("Revenue", "revenue"), ("Gross Profit", "gross_profit"),
                     ("EBITDA", "ebitda"), ("Net Income", "net_income"),
                     ("Operating Cash Flow", "ocf"), ("Capex", "capex")]:
        ws.append([label, *[round(getattr(p, f) / 1000, 1) for p in periods]])
    ws.append(["Gross Margin %", *[p.gm / 100 for p in periods]])
    ws.append(["EBITDA Margin %", *[p.em / 100 for p in periods]])
    for row in ws.iter_rows(min_row=4, max_row=4, min_col=2):
        for c in row:
            c.number_format = "mmm-yy"
    for row in ws.iter_rows(min_row=ws.max_row - 1, max_row=ws.max_row, min_col=2):
        for c in row:
            c.number_format = "0.0%"

    bs = wb.create_sheet("Balance Sheet")
    bs.append(["USD $000s", *[p.end for p in periods]])
    bs.append(["Cash", *[round(p.cash / 1000, 1) for p in periods]])
    bs.append(["Total Debt", *[round(p.debt / 1000, 1) for p in periods]])

    ops = wb.create_sheet("Operating KPIs")
    ops.append(["Metric", *[p.end for p in periods]])
    ops.append(["Headcount", *[p.headcount for p in periods]])
    ops.append(["Customers", *[p.customers for p in periods]])
    if periods[0].arr is not None:
        ops.append(["ARR ($000s)", *[round(p.arr / 1000, 1) for p in periods]])
    wb.save(path)


def lender_letter_pdf(path: Path, company: str, cur: Period) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    s = getSampleStyleSheet()
    m = lambda x: f"${x / 1e6:,.2f} million"  # noqa: E731
    end = f"{cur.end.strftime('%B')} {cur.end.day}, {cur.end.year}"
    ni = (f"net income of {m(cur.net_income)}" if cur.net_income >= 0
          else f"a net loss of {m(-cur.net_income)}")
    body = [
        f"Re: {company} - Quarterly Compliance Certificate",
        f"Dear Lenders, we are pleased to report results for the quarter ended {end}.",
        f"Revenue for the quarter was {m(cur.revenue)}, generating gross profit of "
        f"{m(cur.gross_profit)} (a gross margin of {cur.gm:.1f}%).",
        f"Adjusted EBITDA was {m(cur.ebitda)}, an EBITDA margin of {cur.em:.1f}%, and the "
        f"Company recorded {ni}.",
        f"Cash flow from operating activities was {m(cur.ocf)} and capital expenditures "
        f"totaled {m(cur.capex)}.",
        f"At quarter end the Company held cash and cash equivalents of {m(cur.cash)} against "
        f"total debt of {m(cur.debt)}, and employed {cur.headcount:,} full-time employees "
        f"serving {cur.customers:,} active customers.",
    ]
    if cur.arr is not None:
        body.append(f"Annual recurring revenue (ARR) stood at {m(cur.arr)}.")
    body.append("The Company remains in compliance with all financial covenants.")
    story = []
    for b in body:
        story += [Paragraph(b, s["Normal"]), Spacer(1, 10)]
    SimpleDocTemplate(str(path), pagesize=letter).build(story)


def _round_for_millions(p: Period) -> Period:
    """Lender letters state $ to 2dp of millions; labels must match what is printed."""
    r = lambda x: round(x / 1e4) * 1e4  # noqa: E731
    return Period(p.end, r(p.revenue), r(p.gross_profit), r(p.ebitda), r(p.net_income),
                  r(p.ocf), r(p.capex), r(p.cash), r(p.debt), p.headcount, p.customers,
                  r(p.arr) if p.arr is not None else None)


def _round_thousands(p: Period) -> Period:
    r = lambda x: round(x / 1e3) * 1e3  # noqa: E731
    return Period(p.end, r(p.revenue), r(p.gross_profit), r(p.ebitda), r(p.net_income),
                  r(p.ocf), r(p.capex), r(p.cash), r(p.debt), p.headcount, p.customers,
                  r(p.arr) if p.arr is not None else None)


def generate(out: Path, seed: int = 7) -> list[Path]:
    rng = random.Random(seed)
    (out / "docs").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(parents=True, exist_ok=True)
    written = []

    def emit(name: str, company: str, kind: str, labels: list[dict]):
        (out / "labels" / f"{name}.json").write_text(json.dumps(
            {"document": name, "company": company, "layout": kind, "source": "synthetic",
             "verified": True, "kpis": labels}, indent=2))

    for i, (company, sector, annual) in enumerate(COMPANIES):
        saas = sector in ("Software", "Healthcare IT")
        slug = company.lower().replace(" ", "-").replace(".", "").replace("&", "and")
        q = (i % 4) + 1
        year = 2025
        end = month_end(year, q * 3)
        cur = _round_thousands(make_period(rng, annual, end, 3, saas))
        py = _round_thousands(make_period(rng, annual * 0.9, month_end(year - 1, q * 3), 3, saas))

        name = f"{slug}_q{q}_{year}_board_pack.pdf"
        board_pack_pdf(out / "docs" / name, company, q, year, cur, py, rng)
        emit(name, company, "board_pack", labels_for(cur) + labels_for(py, balances=False))
        written.append(out / "docs" / name)

        months = [_round_thousands(make_period(rng, annual, month_end(year, m), 1, saas))
                  for m in (7, 8, 9)]
        name = f"{slug}_2025_q3_monthly_kpis.xlsx"
        kpi_workbook_xlsx(out / "docs" / name, company, months)
        emit(name, company, "kpi_workbook", [lbl for p in months for lbl in labels_for(p)])
        written.append(out / "docs" / name)

        lq = _round_for_millions(make_period(rng, annual, month_end(2025, 6), 3, saas))
        name = f"{slug}_q2_2025_lender_letter.pdf"
        lender_letter_pdf(out / "docs" / name, company, lq)
        emit(name, company, "lender_letter", labels_for(lq))
        written.append(out / "docs" / name)
    return written


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/data/synthetic")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    files = generate(Path(args.out), args.seed)
    print(f"wrote {len(files)} documents + labels to {args.out}")
