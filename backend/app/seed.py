"""Load the synthetic sample reports so the UI has something to show.

    python -m app.seed                # create companies, upload + queue every sample
    python -m app.seed --approve      # also approve clean, citation-verified values
"""

import argparse
import asyncio
import hashlib
import json
import uuid
from pathlib import Path

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Company, Document, DocumentStatus, KPIValue, ReviewStatus, utcnow
from app.parsing import detect_content_type
from app.queue import enqueue_extraction
from app.routers.kpis import refresh_document_status
from app.storage import get_storage

SAMPLES = Path(__file__).parent.parent / "eval" / "data" / "synthetic"
SECTORS = {
    "Northwind Logistics": "Logistics", "Cobalt Health Systems": "Healthcare IT",
    "Brightline Dental Partners": "Healthcare Services", "Summit Packaging Co.": "Industrials",
    "Ferro Analytics": "Software", "Harbor Pet Brands": "Consumer",
}


async def seed(approve: bool) -> None:
    if not (SAMPLES / "docs").exists():
        from eval.generate_samples import generate

        generate(SAMPLES)
    Base.metadata.create_all(engine)
    storage = get_storage()
    queued = []
    with SessionLocal() as db:
        for label_file in sorted((SAMPLES / "labels").glob("*.json")):
            meta = json.loads(label_file.read_text())
            company = db.scalar(select(Company).where(Company.name == meta["company"]))
            if company is None:
                company = Company(name=meta["company"], sector=SECTORS.get(meta["company"]))
                db.add(company)
                db.flush()
            path = SAMPLES / "docs" / meta["document"]
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if db.scalar(select(Document).where(Document.sha256 == digest)):
                continue
            ctype = detect_content_type(path.name, data)
            key = f"companies/{company.id}/{uuid.uuid4().hex}/{path.name}"
            storage.put(key, data, ctype)
            doc = Document(company_id=company.id, filename=path.name, content_type=ctype,
                           storage_key=key, sha256=digest, size_bytes=len(data),
                           status=DocumentStatus.QUEUED)
            db.add(doc)
            db.commit()
            queued.append(doc.id)
    for doc_id in queued:
        try:
            await enqueue_extraction(doc_id)
        except Exception as e:  # noqa: BLE001 - inline mode: one busy API call shouldn't stop the seed
            print(f"document {doc_id}: {type(e).__name__}: {e} (use Re-extract in the UI)")
    print(f"queued {len(queued)} documents")

    if approve:
        with SessionLocal() as db:
            n, touched = 0, set()
            for k in db.scalars(select(KPIValue).where(
                    KPIValue.review_status == ReviewStatus.PENDING,
                    KPIValue.citation_verified.is_(True))):
                if not k.flags:
                    k.review_status, k.reviewed_at = ReviewStatus.APPROVED, utcnow()
                    touched.add(k.document_id)
                    n += 1
            for doc_id in touched:
                refresh_document_status(db, doc_id)
            db.commit()
            print(f"approved {n} verified values (only those already extracted)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--approve", action="store_true")
    asyncio.run(seed(ap.parse_args().approve))
