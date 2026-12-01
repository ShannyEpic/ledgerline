from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.kpis import METRICS, Metric
from app.models import (
    Company,
    Document,
    DocumentStatus,
    KPIValue,
    ReviewStatus,
    utcnow,
)
from app.schemas import (
    BulkApproveOut,
    DashboardCell,
    DashboardOut,
    DashboardRow,
    DashboardStats,
    KPIOut,
    KPIReview,
    MetricOut,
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
    return sorted(rows, key=lambda k: (k.period_end, order.index(Metric(k.metric))))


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
    kpi = db.get(KPIValue, kpi_id)
    if not kpi:
        raise HTTPException(404, "KPI not found")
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
    return kpi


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
