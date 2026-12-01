"""Citation matching (wrapped table rows) and reviewer citation editing."""

from app.db import SessionLocal
from app.extraction.postprocess import (
    CITATION_NOT_FOUND,
    CONFLICT,
    PAGE_CORRECTED,
    VALUE_NOT_IN_QUOTE,
    citation_candidates,
    find_quote,
    recheck_citation,
    value_in_quote_scaled,
)
from app.models import KPIValue
from app.parsing import ParsedPage

# Real layout from a public earnings release: row labels wrap around their numbers.
WRAPPED = """2024 2025 Change 2024 2025 Change
Revenues 32.1 146.1 355% 56.3 302.1 437%
Net income / (loss) from continuing
(43.6) (119.6) 174% (229.1) 278.6 -222%
operations
Cash used in
operating activities – (34.9) (80.6) 131% (196.8) (432.4) 120%
continuing operations
Purchases of
property, plant and (172.1) (955.5) 455% (390.0) (2,010.0) 415%
equipment"""


def _span(quote: str, text: str = WRAPPED) -> str | None:
    m = find_quote(quote, text)
    return text[m.start:m.end] if m else None


# ---------------------------------------------------------------------------- matching

def test_exact_match_ignores_whitespace_and_case():
    assert _span("revenues   32.1 146.1") == "Revenues 32.1 146.1"


def test_wrapped_rows_match_and_span_covers_the_whole_row():
    assert _span("Net income / (loss) from continuing operations (43.6) (119.6) 174% "
                 "(229.1) 278.6 -222%") == (
        "Net income / (loss) from continuing\n(43.6) (119.6) 174% (229.1) 278.6 -222%\n"
        "operations")
    # Same-size windows: prefer the one that starts like the quote, not the row above.
    assert _span("Cash used in operating activities – continuing operations (34.9) (80.6) "
                 "131% (196.8) (432.4) 120%").startswith("Cash used in")
    assert _span("Purchases of property, plant and equipment (172.1) (955.5) 455% (390.0) "
                 "(2,010.0) 415%").endswith("equipment")


def test_dash_variants_match():
    assert _span("Cash used in operating activities - continuing operations (34.9) (80.6) "
                 "131% (196.8) (432.4) 120%") is not None


def test_words_scattered_across_the_page_do_not_match():
    # Every word exists on the page, but far apart: not a citation.
    assert find_quote("Revenues 2025 equipment (172.1) operations", WRAPPED) is None
    assert find_quote("Revenue was 99.9 billion", WRAPPED) is None


def test_scaled_value_check():
    assert value_in_quote_scaled(146_100_000, "currency", "Revenues 32.1 146.1")  # $ millions
    assert value_in_quote_scaled(4_002_000, "currency", "Net revenue 4,002")  # $ thousands
    assert value_in_quote_scaled(39.0, "percent", "Gross margin % 39.0%")
    assert not value_in_quote_scaled(5_000_000, "currency", "Net revenue 4,002")


def test_recheck_keeps_unrelated_flags_and_moves_page():
    pages = {1: ParsedPage(1, "Page 1", "Intro"), 2: ParsedPage(2, "Page 2", WRAPPED)}
    page, ok, flags = recheck_citation(
        "Revenues 32.1 146.1 355%", 1, 146_100_000, "currency",
        [CITATION_NOT_FOUND, CONFLICT], pages)
    assert (page, ok) == (2, True) and set(flags) == {PAGE_CORRECTED, CONFLICT}

    page, ok, flags = recheck_citation(
        "Revenues 32.1 146.1 355%", 2, 999_000_000, "currency", [], pages,
        search_other_pages=False)
    assert (page, ok, flags) == (2, False, [VALUE_NOT_IN_QUOTE])


def test_candidates_rank_lines_printing_the_value_first():
    pages = [ParsedPage(1, "Page 1", "Revenue grew strongly\nOther text"),
             ParsedPage(2, "Page 2", WRAPPED)]
    found = citation_candidates("Revenue 146.1 (made up)", 146_100_000, "currency",
                                "revenue", pages)
    assert found[0].has_value and found[0].page == 2
    assert WRAPPED[found[0].start:found[0].end] == found[0].text
    assert "146.1" in found[0].text


# ------------------------------------------------------------------------------- API

def _doc_with_kpis(client, samples):
    c = client.post("/api/companies", json={"name": "Ferro Analytics"}).json()
    pdf = next((samples / "docs").glob("ferro-analytics*board_pack.pdf"))
    with open(pdf, "rb") as f:
        doc = client.post("/api/documents", data={"company_id": c["id"]},
                          files={"file": (pdf.name, f, "application/pdf")}).json()
    kpis = client.get(f"/api/documents/{doc['id']}/kpis").json()
    pages = {p["number"]: p for p in client.get(f"/api/documents/{doc['id']}/pages").json()}
    return doc, kpis, pages


def test_kpis_carry_a_highlight_span(client, samples):
    _, kpis, pages = _doc_with_kpis(client, samples)
    revenue = next(k for k in kpis if k["metric"] == "revenue")
    start, end = revenue["quote_span"]
    assert pages[revenue["source_page"]]["text"][start:end] == revenue["source_quote"]
    assert revenue["extracted_source_quote"] == revenue["source_quote"]
    assert revenue["citation_edited_at"] is None


def test_edit_and_restore_citation(client, samples):
    _, kpis, pages = _doc_with_kpis(client, samples)
    rev = next(k for k in kpis if k["metric"] == "revenue")
    url = f"/api/kpis/{rev['id']}/citation"

    # Point at text that holds the number: verified, marked as edited.
    r = client.put(url, json={"source_page": 2, "source_quote": "Net revenue  4,002"})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["source_quote"] == "Net revenue 4,002" and k["citation_verified"]
    assert k["citation_edited_at"] and k["quote_span"] and not k["flags"]
    assert k["extracted_source_quote"] == rev["source_quote"]
    assert k["review_status"] == "pending"  # editing a citation is not approving

    # Text without the number: accepted, but flagged and not verified.
    k = client.put(url, json={"source_page": 2, "source_quote": "Gross profit 1,560"}).json()
    assert not k["citation_verified"] and k["flags"] == ["value_not_in_quote"]

    # Text that isn't on the page, or a page that doesn't exist: rejected.
    bad = client.put(url, json={"source_page": 2, "source_quote": "Revenue was huge"})
    assert bad.status_code == 422 and "not found on Page 2" in bad.json()["detail"]
    assert client.put(url, json={"source_page": 9, "source_quote": "Net revenue"}).status_code \
        == 422
    assert client.put(url, json={"source_page": 2, "source_quote": " "}).status_code == 422
    assert client.put("/api/kpis/99999/citation",
                      json={"source_page": 2, "source_quote": "Net revenue"}).status_code == 404

    # Restore the model's citation.
    k = client.delete(url).json()
    assert k["source_quote"] == rev["source_quote"] and k["source_page"] == rev["source_page"]
    assert k["citation_verified"] and k["citation_edited_at"] is None and not k["flags"]


def test_citation_candidates_endpoint(client, samples):
    _, kpis, _ = _doc_with_kpis(client, samples)
    cash = next(k for k in kpis if k["metric"] == "cash_balance")
    found = client.get(f"/api/kpis/{cash['id']}/citation-candidates").json()
    assert found and found[0]["has_value"] and "3,694" in found[0]["text"]
    assert found[0]["page"] == 3


def test_reextract_keeps_reviewer_citations(client, samples):
    doc, kpis, _ = _doc_with_kpis(client, samples)
    rev = next(k for k in kpis if k["metric"] == "revenue")
    client.put(f"/api/kpis/{rev['id']}/citation",
               json={"source_page": 2, "source_quote": "Net revenue 4,002 3,964"})
    client.post(f"/api/documents/{doc['id']}/reextract")
    after = client.get(f"/api/documents/{doc['id']}/kpis").json()
    kept = [k for k in after if k["metric"] == "revenue" and k["period_end"] == rev["period_end"]]
    assert len(kept) == 1 and kept[0]["source_quote"] == "Net revenue 4,002 3,964"
    assert len(after) == len(kpis)


def test_recheck_citations_repairs_stored_flags(client, samples):
    doc, kpis, _ = _doc_with_kpis(client, samples)
    rev = next(k for k in kpis if k["metric"] == "revenue")
    with SessionLocal() as db:  # simulate a row verified by older, stricter matching
        row = db.get(KPIValue, rev["id"])
        row.source_page, row.citation_verified, row.flags = 1, False, [CITATION_NOT_FOUND]
        db.commit()
    r = client.post(f"/api/documents/{doc['id']}/recheck-citations").json()
    assert r["checked"] == len(kpis) and r["changed"] == 1 and r["verified"] == len(kpis)
    k = next(x for x in client.get(f"/api/documents/{doc['id']}/kpis").json()
             if x["id"] == rev["id"])
    assert k["citation_verified"] and k["source_page"] == 2 and k["flags"] == [PAGE_CORRECTED]
    assert client.post("/api/documents/9999/recheck-citations").status_code == 404
