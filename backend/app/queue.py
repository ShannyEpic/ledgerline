"""Enqueue extraction jobs: Redis (arq) for real deployments, inline for tests."""

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from arq.constants import result_key_prefix
from arq.jobs import Job, JobStatus

from app.config import get_settings

_pool: ArqRedis | None = None


async def get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    return _pool


def job_id_for(document_id: int) -> str:
    return f"extract:{document_id}"


async def enqueue_once(pool, document_id: int) -> bool:
    """Queue an extraction unless one is already waiting or running for this document.

    The job id dedupes double-clicks. arq also refuses an id that still has a stored result
    from an earlier finished run, which would make Re-extract silently do nothing, so a
    stale finished result is cleared and the job queued. Returns False if a job for this
    document is genuinely pending.
    """
    job_id = job_id_for(document_id)
    if await pool.enqueue_job("extract_document", document_id, _job_id=job_id) is not None:
        return True
    if await Job(job_id, pool).status() == JobStatus.complete:
        await pool.delete(f"{result_key_prefix}{job_id}")
        return await pool.enqueue_job("extract_document", document_id, _job_id=job_id) is not None
    return False


async def enqueue_extraction(document_id: int) -> None:
    settings = get_settings()
    if settings.queue_backend == "inline":
        from app.db import SessionLocal
        from app.pipeline import process_document

        with SessionLocal() as db:
            await process_document(db, document_id)
        return
    await enqueue_once(await get_pool(), document_id)
