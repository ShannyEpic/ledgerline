import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Company, Document, DocumentStatus, KPIValue, ReviewStatus
from app.parsing import UnsupportedFileError, detect_content_type
from app.queue import enqueue_extraction
from app.schemas import DocumentOut, PageOut, RunOut
from app.storage import get_storage

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _to_out(db: Session, docs: list[Document]) -> list[DocumentOut]:
    ids = [d.id for d in docs]
    counts = {}
    if ids:
        rows = db.execute(
            select(
                KPIValue.document_id,
                func.count(),
                func.sum(case((KPIValue.review_status == ReviewStatus.PENDING, 1), else_=0)),
                func.sum(case((KPIValue.citation_verified.is_(False), 1), else_=0)),
            ).where(KPIValue.document_id.in_(ids)).group_by(KPIValue.document_id)
        ).all()
        counts = {r[0]: r[1:] for r in rows}
    out = []
    for d in docs:
        o = DocumentOut.model_validate(d)
        o.company_name = d.company.name if d.company else None
        total, pending, flagged = counts.get(d.id, (0, 0, 0))
        o.kpi_count, o.pending_count, o.flagged_count = total, int(pending or 0), int(flagged or 0)
        out.append(o)
    return out


def _get_doc(db: Session, document_id: int) -> Document:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(company_id: int | None = None, status: str | None = None,
                   db: Session = Depends(get_db)):
    q = select(Document).order_by(Document.created_at.desc(), Document.id.desc())
    if company_id is not None:
        q = q.where(Document.company_id == company_id)
    if status:
        q = q.where(Document.status == status)
    return _to_out(db, list(db.scalars(q)))


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(company_id: int = Form(...), file: UploadFile = File(...),
                          db: Session = Depends(get_db)):
    settings = get_settings()
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(404, "Company not found")
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty file")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    filename = file.filename or "report"
    try:
        content_type = detect_content_type(filename, data)
    except UnsupportedFileError as e:
        raise HTTPException(415, str(e)) from e

    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(
        select(Document).where(Document.company_id == company_id, Document.sha256 == digest)
    )
    if existing:
        raise HTTPException(409, f"This file was already uploaded as document {existing.id}")

    key = f"companies/{company_id}/{uuid.uuid4().hex}/{filename}"
    get_storage().put(key, data, content_type)
    doc = Document(company_id=company_id, filename=filename, content_type=content_type,
                   storage_key=key, sha256=digest, size_bytes=len(data),
                   status=DocumentStatus.QUEUED)
    db.add(doc)
    db.commit()
    await enqueue_extraction(doc.id)
    db.refresh(doc)
    return _to_out(db, [doc])[0]


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, db: Session = Depends(get_db)):
    return _to_out(db, [_get_doc(db, document_id)])[0]


@router.get("/{document_id}/pages", response_model=list[PageOut])
def get_pages(document_id: int, db: Session = Depends(get_db)):
    return _get_doc(db, document_id).pages


@router.get("/{document_id}/runs", response_model=list[RunOut])
def get_runs(document_id: int, db: Session = Depends(get_db)):
    return _get_doc(db, document_id).runs


@router.get("/{document_id}/file")
def download_file(document_id: int, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    data = get_storage().get(doc.storage_key)
    return Response(content=data, media_type=doc.content_type,
                    headers={"Content-Disposition": f'inline; filename="{doc.filename}"'})


@router.post("/{document_id}/reextract", response_model=DocumentOut)
async def reextract(document_id: int, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    if doc.status == DocumentStatus.PROCESSING:
        raise HTTPException(409, "Extraction already running")
    doc.status = DocumentStatus.QUEUED
    db.commit()
    await enqueue_extraction(doc.id)
    db.refresh(doc)
    return _to_out(db, [doc])[0]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, db: Session = Depends(get_db)):
    db.delete(_get_doc(db, document_id))
    db.commit()
