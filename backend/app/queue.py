"""Enqueue extraction jobs: Redis (arq) for real deployments, inline for tests."""

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.config import get_settings

_pool: ArqRedis | None = None


async def get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return _pool


async def enqueue_extraction(document_id: int) -> None:
    settings = get_settings()
    if settings.queue_backend == "inline":
        from app.db import SessionLocal
        from app.pipeline import process_document

        with SessionLocal() as db:
            await process_document(db, document_id)
        return
    pool = await get_pool()
    # The job id dedupes double-clicks: one pending extraction per document.
    await pool.enqueue_job("extract_document", document_id, _job_id=f"extract:{document_id}")
