"""Document processing: fetch from storage -> parse pages -> extract -> verify -> persist."""

import logging

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.extraction.postprocess import normalize
from app.extraction.providers import ExtractionError, Extractor, get_extractor
from app.models import (
    Document,
    DocumentPage,
    DocumentStatus,
    ExtractionRun,
    KPIValue,
    ReviewStatus,
    utcnow,
)
from app.parsing import ParsedPage, UnsupportedFileError, parse_document
from app.storage import get_storage

log = logging.getLogger(__name__)


def _load_pages(db: Session, doc: Document) -> list[ParsedPage]:
    if doc.pages:
        return [ParsedPage(p.number, p.label, p.text) for p in doc.pages]
    data = get_storage().get(doc.storage_key)
    parsed = parse_document(data, doc.content_type)
    for p in parsed:
        db.add(DocumentPage(document_id=doc.id, number=p.number, label=p.label, text=p.text))
    doc.page_count = len(parsed)
    db.flush()
    return parsed


async def process_document(db: Session, document_id: int, extractor: Extractor | None = None
                           ) -> Document:
    doc = db.get(Document, document_id)
    if doc is None:
        raise LookupError(f"document {document_id} not found")

    extractor = extractor or get_extractor(get_settings())
    doc.status = DocumentStatus.PROCESSING
    doc.error = None
    run = ExtractionRun(document_id=doc.id, extractor=extractor.name)
    db.add(run)
    db.commit()

    try:
        pages = _load_pages(db, doc)
        db.commit()
        output = await extractor.extract(pages, doc.filename)
    except (ExtractionError, UnsupportedFileError) as e:
        # Permanent failure: record it and stop. Transient errors propagate to the worker.
        db.rollback()
        run.status, run.error, run.finished_at = "failed", str(e), utcnow()
        doc.status, doc.error = DocumentStatus.FAILED, str(e)
        db.commit()
        log.warning("document %s failed: %s", doc.id, e)
        return doc
    except Exception:
        db.rollback()
        run.status, run.error, run.finished_at = "failed", "transient error, retrying", utcnow()
        doc.status = DocumentStatus.QUEUED
        db.commit()
        raise

    normalized = normalize(output.result.kpis, pages)

    # Re-extraction replaces unreviewed values but never overwrites human work: review
    # decisions and citations a reviewer fixed both survive.
    db.execute(
        delete(KPIValue).where(
            KPIValue.document_id == doc.id,
            KPIValue.review_status == ReviewStatus.PENDING,
            KPIValue.citation_edited_at.is_(None),
        )
    )
    reviewed = {
        (k.metric, k.period_end)
        for k in db.query(KPIValue).filter(KPIValue.document_id == doc.id).all()
    }
    for k in normalized:
        if (k.metric, k.period_end) in reviewed:
            continue
        db.add(
            KPIValue(
                document_id=doc.id,
                company_id=doc.company_id,
                run_id=run.id,
                metric=k.metric,
                period_type=k.period_type,
                period_end=k.period_end,
                period_label=k.period_label,
                unit=k.unit,
                currency=k.currency,
                value=k.value,
                extracted_value=k.value,
                source_page=k.source_page,
                source_quote=k.source_quote,
                extracted_source_page=k.source_page,
                extracted_source_quote=k.source_quote,
                citation_verified=k.citation_verified,
                flags=k.flags,
            )
        )

    run.status = "succeeded"
    run.model = output.model
    run.input_tokens = output.input_tokens
    run.output_tokens = output.output_tokens
    run.raw_output = output.result.model_dump()
    run.finished_at = utcnow()
    db.flush()
    # A re-extraction that adds nothing new for a person to decide leaves the document reviewed.
    pending = db.scalar(select(func.count()).where(
        KPIValue.document_id == doc.id, KPIValue.review_status == ReviewStatus.PENDING))
    has_values = db.scalar(select(func.count()).where(KPIValue.document_id == doc.id))
    doc.status = (DocumentStatus.REVIEWED if has_values and not pending
                  else DocumentStatus.NEEDS_REVIEW)
    db.commit()
    log.info("document %s: %d KPIs extracted by %s", doc.id, len(normalized), extractor.name)
    return doc
