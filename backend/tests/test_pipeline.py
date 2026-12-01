import asyncio

import pytest

from app.db import SessionLocal
from app.extraction.providers import ExtractionError
from app.models import Company, Document, DocumentStatus
from app.pipeline import process_document
from app.storage import get_storage


class Failing:
    name = "failing"

    def __init__(self, exc):
        self.exc = exc

    async def extract(self, pages, filename):
        raise self.exc


def _doc(db, samples) -> Document:
    pdf = next((samples / "docs").glob("*lender_letter.pdf"))
    c = Company(name="Acme")
    db.add(c)
    db.flush()
    get_storage().put("t/acme.pdf", pdf.read_bytes(), "application/pdf")
    d = Document(company_id=c.id, filename="acme.pdf", content_type="application/pdf",
                 storage_key="t/acme.pdf", sha256="x", size_bytes=1)
    db.add(d)
    db.commit()
    return d


def test_permanent_failure_marks_document_failed(samples):
    with SessionLocal() as db:
        d = _doc(db, samples)
        asyncio.run(process_document(db, d.id, Failing(ExtractionError("model declined"))))
        db.refresh(d)
        assert d.status == DocumentStatus.FAILED and "declined" in d.error
        assert d.runs[-1].status == "failed"


def test_transient_failure_requeues_and_raises(samples):
    with SessionLocal() as db:
        d = _doc(db, samples)
        with pytest.raises(TimeoutError):
            asyncio.run(process_document(db, d.id, Failing(TimeoutError())))
        db.refresh(d)
        assert d.status == DocumentStatus.QUEUED
