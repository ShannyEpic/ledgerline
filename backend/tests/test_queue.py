"""Job dedupe must stop double-clicks but never block a Re-extract after a finished run."""

import asyncio

from arq.jobs import JobStatus

import app.queue as queue


class FakePool:
    """Mimics arq: enqueue_job returns None when the job id is already taken."""

    def __init__(self):
        self.pending: set[str] = set()
        self.results: set[str] = set()  # finished jobs whose result is still stored
        self.deleted: list[str] = []

    async def enqueue_job(self, fn, *args, _job_id=None, **kw):
        if _job_id in self.pending or _job_id in self.results:
            return None
        self.pending.add(_job_id)
        return object()

    async def delete(self, key):
        self.deleted.append(key)
        self.results.discard(key.removeprefix("arq:result:"))


def _use_status(monkeypatch, pool):
    class FakeJob:
        def __init__(self, job_id, _pool):
            self.job_id = job_id

        async def status(self):
            if self.job_id in pool.results:
                return JobStatus.complete
            return JobStatus.queued if self.job_id in pool.pending else JobStatus.not_found

    monkeypatch.setattr(queue, "Job", FakeJob)


def test_first_enqueue_and_double_click(monkeypatch):
    pool = FakePool()
    _use_status(monkeypatch, pool)
    assert asyncio.run(queue.enqueue_once(pool, 7)) is True
    assert asyncio.run(queue.enqueue_once(pool, 7)) is False  # already waiting: deduped
    assert pool.pending == {"extract:7"}


def test_stale_finished_result_does_not_block_reextract(monkeypatch):
    pool = FakePool()
    pool.results.add("extract:7")  # finished earlier, result still stored for an hour
    _use_status(monkeypatch, pool)
    assert asyncio.run(queue.enqueue_once(pool, 7)) is True
    assert pool.deleted == ["arq:result:extract:7"] and "extract:7" in pool.pending


def test_worker_does_not_keep_results():
    from app.worker import WorkerSettings

    assert WorkerSettings.keep_result == 0
