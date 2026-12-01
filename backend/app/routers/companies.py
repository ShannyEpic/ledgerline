import csv
import io

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.kpis import METRICS, Metric
from app.models import Company, Document, KPIValue, ReviewStatus
from app.schemas import CompanyCreate, CompanyOut

router = APIRouter(prefix="/api/companies", tags=["companies"])


def _with_counts(db: Session, companies: list[Company]) -> list[CompanyOut]:
    ids = [c.id for c in companies]
    if not ids:
        return []
    doc_counts = dict(
        db.execute(
            select(Document.company_id, func.count()).where(Document.company_id.in_(ids))
            .group_by(Document.company_id)
        ).all()
    )
    pending = dict(
        db.execute(
            select(KPIValue.company_id,
                   func.sum(case((KPIValue.review_status == ReviewStatus.PENDING, 1), else_=0)))
            .where(KPIValue.company_id.in_(ids)).group_by(KPIValue.company_id)
        ).all()
    )
    out = []
    for c in companies:
        o = CompanyOut.model_validate(c)
        o.document_count = doc_counts.get(c.id, 0)
        o.pending_review = int(pending.get(c.id) or 0)
        out.append(o)
    return out


@router.get("", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)):
    return _with_counts(db, list(db.scalars(select(Company).order_by(Company.name))))


@router.post("", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(body: CompanyCreate, db: Session = Depends(get_db)):
    company = Company(name=body.name.strip(), sector=body.sector, currency=body.currency.upper())
    db.add(company)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, f"Company '{body.name}' already exists") from e
    return _with_counts(db, [company])[0]


@router.get("/{company_id}", response_model=CompanyOut)
def get_company(company_id: int, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Company not found")
    return _with_counts(db, [company])[0]


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(company_id: int, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Company not found")
    db.delete(company)
    db.commit()


@router.get("/{company_id}/export.csv")
def export_company_csv(company_id: int, db: Session = Depends(get_db)):
    """Reviewed KPIs only, one row per metric per period, with the source citation."""
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Company not found")
    rows = db.scalars(
        select(KPIValue)
        .where(KPIValue.company_id == company_id,
               KPIValue.review_status.in_([ReviewStatus.APPROVED, ReviewStatus.EDITED]))
        .order_by(KPIValue.period_end, KPIValue.metric)
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["company", "metric", "label", "period_type", "period_end", "period_label",
                "value", "unit", "currency", "review_status", "document_id", "source_page",
                "source_quote"])
    for k in rows:
        w.writerow([company.name, k.metric, METRICS[Metric(k.metric)].label, k.period_type,
                    k.period_end.isoformat(), k.period_label, k.value, k.unit, k.currency or "",
                    k.review_status, k.document_id, k.source_page, k.source_quote])
    filename = f"{company.name.lower().replace(' ', '-')}-kpis.csv"
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
