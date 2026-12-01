"""Background work: one job at a time, in submission order.

What runs follows the job state (D27): `preparing` converts the models once with the engine and
arranges the plate; `queued` slices the arranged plate.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from pocketslicer.domain.jobs import JobState, SliceError
from pocketslicer.domain.plate import PlateError
from pocketslicer.plates import build_plate
from pocketslicer.ports import SlicerEngine
from pocketslicer.store import JobStore

log = logging.getLogger(__name__)


class SliceWorker:
    def __init__(self, store: JobStore, engine: SlicerEngine) -> None:
        self._store = store
        self._engine = engine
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
                log.error("unexpected error in a job: %s", type(exc).__name__)
                job = self._store.get(job_id)
                if job is not None and job.is_busy:
                    job.fail(SliceError.ENGINE_FAILED, self._store.now())
            finally:
                self._busy = False
                self._queue.task_done()

    async def _process(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job is None:  # removed before it ran
            return
        if job.state is JobState.PREPARING:
            await self._prepare(job_id)
        elif job.state is JobState.QUEUED:
            await self._slice(job_id)

    async def _prepare(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job is None:
            return
        model_3mf = self._store.model_3mf(job_id)
        if not job.prepared or not model_3mf.is_file():
            models_dir = self._store.models_dir(job_id)
            outcome = await self._engine.prepare(
                [models_dir / name for name in job.models], model_3mf, self._store.folder(job_id)
            )
            if outcome.error is not None:
                job.prepared = False  # nothing to re-arrange: the job ends here
                self._fail_preparing(job_id, outcome.error, outcome.detail)
                return
        plate_error = await asyncio.to_thread(
            build_plate,
            model_3mf,
            self._store.plate(job_id),
            self._store.mesh(job_id),
            job.plate_settings,
        )
        if plate_error is PlateError.MODEL_INVALID:
            # The engine's own 3MF cannot be read: no settings change can fix it.
            job.prepared = False
            self._fail_preparing(job_id, SliceError.MODEL_INVALID, None)
            return
        job.ready(self._store.now(), plate_error.value if plate_error else None)
        log.info("plate ready: models=%d plate_error=%s", len(job.models), plate_error or "none")

    def _fail_preparing(self, job_id: str, error: SliceError, detail: str | None) -> None:
        job = self._store.get(job_id)
        if job is not None:
            job.fail(error, self._store.now(), detail)

    async def _slice(self, job_id: str) -> None:
        job = self._store.get(job_id)
        if job is None:
            return
        job.start()
        # R11: a run that writes nothing must not find an older G-code and pass for a success.
        self._store.output(job_id).unlink(missing_ok=True)
        outcome = await self._engine.slice(
            self._store.config(job_id),  # the merged job config (D22)
            self._store.plate(job_id),  # the arranged plate, never re-arranged (D27)
            self._store.output(job_id),
            self._store.folder(job_id),
            job.models,
        )
        if outcome.error is None:
            job.finish(self._store.now())
        else:
            job.fail(outcome.error, self._store.now(), outcome.detail)
