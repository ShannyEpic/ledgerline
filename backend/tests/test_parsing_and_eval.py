import asyncio
import json

import pytest

from app.extraction.providers import HeuristicExtractor
from app.parsing import UnsupportedFileError, detect_content_type, parse_document
from eval.run import score, values_match


def test_detects_types(samples):
    pdf = next((samples / "docs").glob("*.pdf"))
    xlsx = next((samples / "docs").glob("*.xlsx"))
    assert detect_content_type(pdf.name, pdf.read_bytes()) == "application/pdf"
    assert "spreadsheetml" in detect_content_type(xlsx.name, xlsx.read_bytes())
    with pytest.raises(UnsupportedFileError):
        detect_content_type("notes.txt", b"hello")


def test_excel_sheets_become_pages_with_percent_formatting(samples):
    xlsx = next((samples / "docs").glob("*monthly_kpis.xlsx"))
    pages = parse_document(xlsx.read_bytes(), detect_content_type(xlsx.name, xlsx.read_bytes()))
    assert [p.label for p in pages][:2] == ["Sheet: P&L", "Sheet: Balance Sheet"]
    margin_row = next(line for line in pages[0].text.splitlines() if "Gross Margin" in line)
    assert "%" in margin_row and "0." not in margin_row.split("\t")[2]


def test_pdf_pages_numbered(samples):
    pdf = next((samples / "docs").glob("*board_pack.pdf"))
    pages = parse_document(pdf.read_bytes(), "application/pdf")
    assert [p.number for p in pages] == [1, 2, 3]
    assert "Income Statement" in pages[1].text


def test_values_match_tolerances():
    assert values_match("revenue", 1_000_000, 1_004_000)
    assert not values_match("revenue", 1_000_000, 1_010_000)
    assert values_match("gross_margin_pct", 45.0, 45.04)
    assert not values_match("gross_margin_pct", 45.0, 0.45)


def test_heuristic_baseline_scores_board_pack(samples):
    pdf = next((samples / "docs").glob("*board_pack.pdf"))
    label = json.loads((samples / "labels" / f"{pdf.name}.json").read_text())
    pages = parse_document(pdf.read_bytes(), "application/pdf")
    out = asyncio.run(HeuristicExtractor().extract(pages, pdf.name))
    from app.extraction.postprocess import normalize

    correct, misses, _ = score(label["kpis"], normalize(out.result.kpis, pages))
    # Baseline gets the current-period table values but misses prior-year comparatives.
    assert correct >= 10 and len(misses) >= 7
