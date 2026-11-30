"""Background slicing: one job at a time, in submission order."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path

from pocketslicer.domain.jobs import SliceError
from pocketslicer.ports import SlicerEngine
from pocketslicer.store import JobStore

log = logging.getLogger(__name__)


class SliceWorker:
    def __init__(self, store: JobStore, engine: SlicerEngine, profiles_dir: Path) -> None:
        self._store = store
        self._engine = engine
        self._profiles_dir = profiles_dir
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._busy = False

    @property
    def pending(self) -> int:
        """Jobs submitted and not finished yet (queued or slicing)."""
        return self._queue.qsize() + (1 if self._busy else 0)

    def submit(self, job_id: str) -> None:
        self._queue.put_nowait(job_id)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def drain(self) -> None:
        """Waits until every submitted job has been processed (tests)."""
        await self._queue.join()

    async def _run(self) -> None:
        while True:
            job_id = await self._queue.get()
            self._busy = True
            try:
                await self._process(job_id)
            except Exception as exc:
                # Only the exception type: messages may contain user file names.
                log.error("unexpected error while slicing: %s", type(exc).__name__)
                job = self._store.get(job_id)
                if job is not None and not job.is_final:
                    job.fail(SliceError.ENGINE_FAILED, self._store.now())
            finally:
                self._busy = False
                self._queue.task_done()

    async def _process(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job is None:  # removed before it ran
            return
        job.start()
        models_dir = self._store.models_dir(job_id)
        outcome = await self._engine.slice(
            self._profiles_dir / job.profile,
            [models_dir / name for name in job.models],
            self._store.output(job_id),
            self._store.folder(job_id),
        )
        if outcome.error is None:
            job.finish(self._store.now())
        else:
            job.fail(outcome.error, self._store.now())
