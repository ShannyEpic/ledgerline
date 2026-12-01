"""arq worker: `arq app.worker.WorkerSettings`.

Runs extraction jobs pulled from Redis. Transient failures (rate limits, network, 5xx,
from either LLM provider) raise `Retry` with backoff; permanent failures are recorded on the
document by the pipeline.
"""

import logging

import anthropic
from arq import Retry
from arq.connections import RedisSettings

from app.config import get_settings
from app.db import SessionLocal
from app.extraction.providers import TransientExtractionError
from app.models import Document, DocumentStatus
from app.pipeline import process_document

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ledgerline.worker")

MAX_TRIES = 5


async def extract_document(ctx: dict, document_id: int) -> str:
    with SessionLocal() as db:
        try:
            doc = await process_document(db, document_id)
            return doc.status
        except (TransientExtractionError, anthropic.RateLimitError,
                anthropic.APIConnectionError, anthropic.InternalServerError) as e:
            tries = ctx.get("job_try", 1)
            if tries >= MAX_TRIES:
                doc = db.get(Document, document_id)
                if doc:
                    doc.status, doc.error = DocumentStatus.FAILED, f"gave up after retries: {e}"
                    db.commit()
                raise
            log.warning("document %s transient error (try %s): %s", document_id, tries, e)
            raise Retry(defer=min(60, 5 * 2**tries)) from e


class WorkerSettings:
    functions = [extract_document]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    max_tries = MAX_TRIES
    job_timeout = 600
    # Don't remember finished jobs: a stored result blocks re-queueing the same job id,
    # and this app's job ids (extract:{document_id}) are meant to be reused.
    keep_result = 0
