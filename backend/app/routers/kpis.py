from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.extraction.postprocess import citation_candidates, find_quote, recheck_citation
from app.kpis import METRICS, Metric
from app.models import (
    Company,
    Document,
    DocumentPage,
    DocumentStatus,
    KPIValue,
    ReviewStatus,
    utcnow,
)
from app.parsing import ParsedPage
from app.schemas import (
    BulkApproveOut,
    CitationCandidateOut,
    CitationUpdate,
    DashboardCell,
    DashboardOut,
    DashboardRow,
    DashboardStats,
    KPIOut,
    KPIReview,
    MetricOut,
    RecheckOut,
    SeriesPoint,
)

router = APIRouter(prefix="/api", tags=["kpis"])

ACCEPTED = (ReviewStatus.APPROVED, ReviewStatus.EDITED)


@router.get("/metrics", response_model=list[MetricOut])
def list_metrics():
    return [MetricOut(metric=d.metric.value, label=d.label, unit=d.unit.value,
                      definition=d.definition) for d in METRICS.values()]


@router.get("/documents/{document_id}/kpis", response_model=list[KPIOut])
def document_kpis(document_id: int, db: Session = Depends(get_db)):
    if not db.get(Document, document_id):
        raise HTTPException(404, "Document not found")
    order = list(METRICS)
    rows = db.scalars(select(KPIValue).where(KPIValue.document_id == document_id)).all()
    pages = _pages(db, document_id)
    return [_out(k, pages) for k in
            sorted(rows, key=lambda k: (k.period_end, order.index(Metric(k.metric))))]


def _pages(db: Session, document_id: int) -> dict[int, ParsedPage]:
    rows = db.scalars(select(DocumentPage).where(DocumentPage.document_id == document_id))
    return {p.number: ParsedPage(p.number, p.label, p.text) for p in rows}


def _out(kpi: KPIValue, pages: dict[int, ParsedPage]) -> KPIOut:
    """KPI plus where its quote sits in the page text, so the UI can highlight it."""
    out = KPIOut.model_validate(kpi)
    page = pages.get(kpi.source_page)
    match = find_quote(kpi.source_quote, page.text) if page else None
    if match:
        out.quote_span = [match.start, match.end]
    return out


def _get_kpi(db: Session, kpi_id: int) -> KPIValue:
    kpi = db.get(KPIValue, kpi_id)
    if not kpi:
        raise HTTPException(404, "KPI not found")
    return kpi


def refresh_document_status(db: Session, document_id: int) -> None:
    db.flush()  # sessions don't autoflush; the count below must see this request's changes
    doc = db.get(Document, document_id)
    pending = db.scalar(
        select(func.count()).where(KPIValue.document_id == document_id,
                                   KPIValue.review_status == ReviewStatus.PENDING)
    )
    if doc and doc.status in (DocumentStatus.NEEDS_REVIEW, DocumentStatus.REVIEWED):
        doc.status = DocumentStatus.REVIEWED if pending == 0 else DocumentStatus.NEEDS_REVIEW


@router.patch("/kpis/{kpi_id}", response_model=KPIOut)
def review_kpi(kpi_id: int, body: KPIReview, db: Session = Depends(get_db)):
    kpi = _get_kpi(db, kpi_id)
    if body.action == "approve":
        kpi.review_status = ReviewStatus.APPROVED
        kpi.value = kpi.extracted_value
    elif body.action == "reject":
        kpi.review_status = ReviewStatus.REJECTED
    elif body.action == "edit":
        if body.value is None:
            raise HTTPException(422, "value is required to edit")
        kpi.value = body.value
        kpi.review_status = (ReviewStatus.APPROVED if body.value == kpi.extracted_value
                             else ReviewStatus.EDITED)
    else:  # reset
        kpi.review_status = ReviewStatus.PENDING
        kpi.value = kpi.extracted_value
    kpi.reviewer_note = body.note if body.note is not None else kpi.reviewer_note
    kpi.reviewed_at = None if body.action == "reset" else utcnow()
    refresh_document_status(db, kpi.document_id)
    db.commit()
    return _out(kpi, _pages(db, kpi.document_id))


@router.put("/kpis/{kpi_id}/citation", response_model=KPIOut)
def update_citation(kpi_id: int, body: CitationUpdate, db: Session = Depends(get_db)):
    """A reviewer points the value at different text. The text must be on that page."""
    kpi = _get_kpi(db, kpi_id)
    pages = _pages(db, kpi.document_id)
    page = pages.get(body.source_page)
    if page is None:
        raise HTTPException(422, f"Page {body.source_page} does not exist in this document")
    quote = " ".join(body.source_quote.split())
    if not find_quote(quote, page.text):
        raise HTTPException(
            422, f"That text was not found on {page.label}. Select it directly from the page.")
    if kpi.extracted_source_quote is None:  # rows created before citations were editable
        kpi.extracted_source_page, kpi.extracted_source_quote = kpi.source_page, kpi.source_quote
    kpi.source_page, kpi.source_quote = body.source_page, quote
    _, kpi.citation_verified, kpi.flags = recheck_citation(
        quote, body.source_page, kpi.value, kpi.unit, kpi.flags, pages,
        search_other_pages=False)
    kpi.citation_edited_at = utcnow()
    db.commit()
    return _out(kpi, pages)


@router.delete("/kpis/{kpi_id}/citation", response_model=KPIOut)
def restore_citation(kpi_id: int, db: Session = Depends(get_db)):
    """Go back to the model's original citation."""
    kpi = _get_kpi(db, kpi_id)
    pages = _pages(db, kpi.document_id)
    if kpi.citation_edited_at is not None and kpi.extracted_source_quote is not None:
        kpi.source_page = kpi.extracted_source_page or kpi.source_page
        kpi.source_quote = kpi.extracted_source_quote
        kpi.source_page, kpi.citation_verified, kpi.flags = recheck_citation(
            kpi.source_quote, kpi.source_page, kpi.value, kpi.unit, kpi.flags, pages)
        kpi.citation_edited_at = None
        db.commit()
    return _out(kpi, pages)


@router.get("/kpis/{kpi_id}/citation-candidates", response_model=list[CitationCandidateOut])
def candidates(kpi_id: int, limit: int = 6, db: Session = Depends(get_db)):
    """Lines that look related to this value, for highlighting and one-click citing."""
    kpi = _get_kpi(db, kpi_id)
    pages = sorted(_pages(db, kpi.document_id).values(), key=lambda p: p.number)
    found = citation_candidates(kpi.source_quote, kpi.value, kpi.unit, kpi.metric, pages,
                                limit=max(1, min(limit, 20)))
    return [CitationCandidateOut(**c.__dict__) for c in found]


@router.post("/documents/{document_id}/recheck-citations", response_model=RecheckOut)
def recheck_citations(document_id: int, db: Session = Depends(get_db)):
    """Re-run citation checks on stored quotes (no LLM call), e.g. after matching improves.

    Citations a reviewer set keep their page; the model's citations may be moved to the page
    their quote is actually on.
    """
    if not db.get(Document, document_id):
        raise HTTPException(404, "Document not found")
    pages = _pages(db, document_id)
    rows = db.scalars(select(KPIValue).where(KPIValue.document_id == document_id)).all()
    changed = 0
    for k in rows:
        before = (k.source_page, k.citation_verified, list(k.flags))
        k.source_page, k.citation_verified, k.flags = recheck_citation(
            k.source_quote, k.source_page, k.value, k.unit, k.flags, pages,
            search_other_pages=k.citation_edited_at is None)
        changed += before != (k.source_page, k.citation_verified, k.flags)
    db.commit()
    return RecheckOut(checked=len(rows), verified=sum(k.citation_verified for k in rows),
                      changed=changed)


@router.post("/documents/{document_id}/approve-verified", response_model=BulkApproveOut)
def approve_verified(document_id: int, db: Session = Depends(get_db)):
    """Approve every pending value whose citation checked out and that carries no flags."""
    if not db.get(Document, document_id):
        raise HTTPException(404, "Document not found")
    rows = db.scalars(
        select(KPIValue).where(KPIValue.document_id == document_id,
                               KPIValue.review_status == ReviewStatus.PENDING,
                               KPIValue.citation_verified.is_(True))
    ).all()
    n = 0
    for k in rows:
        if k.flags:
            continue
        k.review_status, k.reviewed_at = ReviewStatus.APPROVED, utcnow()
        n += 1
    refresh_document_status(db, document_id)
    db.commit()
    return BulkApproveOut(approved=n)


@router.get("/companies/{company_id}/kpis", response_model=list[KPIOut])
def company_kpis(company_id: int, include_pending: bool = False, db: Session = Depends(get_db)):
    if not db.get(Company, company_id):
        raise HTTPException(404, "Company not found")
    statuses = [*ACCEPTED, ReviewStatus.PENDING] if include_pending else list(ACCEPTED)
    return db.scalars(
        select(KPIValue)
        .where(KPIValue.company_id == company_id, KPIValue.review_status.in_(statuses))
        .order_by(KPIValue.period_end, KPIValue.id)
    ).all()


@router.get("/kpis/series", response_model=list[SeriesPoint])
def series(metric: str, company_id: int | None = None, include_pending: bool = False,
           db: Session = Depends(get_db)):
    """Time series of one metric across companies (reviewed values only by default)."""
    if metric not in Metric.__members__.values():
        raise HTTPException(422, f"Unknown metric {metric}")
    statuses = [*ACCEPTED, ReviewStatus.PENDING] if include_pending else list(ACCEPTED)
    q = (
        select(KPIValue, Company.name)
        .join(Company, Company.id == KPIValue.company_id)
        .where(KPIValue.metric == metric, KPIValue.review_status.in_(statuses))
        .order_by(KPIValue.period_end)
    )
    if company_id is not None:
        q = q.where(KPIValue.company_id == company_id)
    points: dict[tuple, SeriesPoint] = {}
    for k, name in db.execute(q).all():
        # If two documents report the same period, prefer the reviewed / most recent one.
        key = (k.company_id, k.period_end)
        prev = points.get(key)
        if prev and prev.review_status in ACCEPTED and k.review_status not in ACCEPTED:
            continue
        points[key] = SeriesPoint(company_id=k.company_id, company_name=name,
                                  period_end=k.period_end, period_label=k.period_label,
                                  value=k.value, review_status=k.review_status)
    return list(points.values())


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(db: Session = Depends(get_db)):
    companies = list(db.scalars(select(Company).order_by(Company.name)))
    accepted = db.scalars(
        select(KPIValue).where(KPIValue.review_status.in_(ACCEPTED))
        .order_by(KPIValue.period_end, KPIValue.id)
    ).all()
    latest: dict[int, dict[str, DashboardCell]] = {c.id: {} for c in companies}
    for k in accepted:  # ordered by period, so later periods overwrite earlier ones
        latest.setdefault(k.company_id, {})[k.metric] = DashboardCell(
            value=k.value, period_end=k.period_end, period_label=k.period_label,
            kpi_id=k.id, document_id=k.document_id)

    total = db.scalar(select(func.count()).select_from(KPIValue)) or 0
    verified = db.scalar(
        select(func.count()).where(KPIValue.citation_verified.is_(True))) or 0
    reviewed = db.scalar(
        select(func.count()).where(KPIValue.review_status != ReviewStatus.PENDING)) or 0
    approved_clean = db.scalar(
        select(func.count()).where(KPIValue.review_status == ReviewStatus.APPROVED)) or 0
    stats = DashboardStats(
        companies=len(companies),
        documents=db.scalar(select(func.count()).select_from(Document)) or 0,
        documents_needing_review=db.scalar(
            select(func.count()).where(Document.status == DocumentStatus.NEEDS_REVIEW)) or 0,
        kpis_extracted=total,
        kpis_reviewed=reviewed,
        citation_verified_rate=verified / total if total else None,
        approved_without_edit_rate=approved_clean / reviewed if reviewed else None,
    )
    rows = [DashboardRow(company_id=c.id, company_name=c.name, sector=c.sector,
                         latest=latest.get(c.id, {})) for c in companies]
    return DashboardOut(stats=stats, rows=rows)
