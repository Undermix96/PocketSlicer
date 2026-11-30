"""Job registry (in memory) and job folders on disk.

Layout: <DATA_DIR>/jobs/<job id>/{models/, config.ini, output.gcode, engine.log,
prusaslicer-datadir/}. `config.ini` is the merged job config (D22).
Job state lives in memory only: after a restart the old folders are removed (prototype, P2).
Retention (D16): finished jobs older than RETENTION_HOURS are deleted; 0 disables cleanup.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pocketslicer.domain.gcode_stats import GcodeStats, parse_stats
from pocketslicer.domain.jobs import Job
from pocketslicer.domain.names import gcode_name

log = logging.getLogger(__name__)

_STATS_TAIL_BYTES = 256 * 1024


def utc_now() -> datetime:
    return datetime.now(UTC)


class JobStore:
    def __init__(self, data_dir: Path, clock: Callable[[], datetime] = utc_now) -> None:
        self._root = data_dir / "jobs"
        self._clock = clock
        self._jobs: dict[str, Job] = {}

    def now(self) -> datetime:
        return self._clock()

    def reset_disk(self) -> None:
        """Removes job folders left by a previous run (their state was in memory)."""
        if self._root.exists():
            shutil.rmtree(self._root, ignore_errors=True)
        self._root.mkdir(parents=True, exist_ok=True)

    def folder(self, job_id: str) -> Path:
        return self._root / job_id

    def models_dir(self, job_id: str) -> Path:
        return self.folder(job_id) / "models"

    def output(self, job_id: str) -> Path:
        return self.folder(job_id) / "output.gcode"

    def config(self, job_id: str) -> Path:
        return self.folder(job_id) / "config.ini"

    def create(
        self,
        presets: dict[str, str],
        overrides: dict[str, str],
        model_names: list[str],
        config_text: str,
    ) -> Job:
        """Registers a job, creates its folder and writes its config (D22)."""
        job_id = uuid.uuid4().hex
        job = Job(
            id=job_id,
            created_at=self._clock(),
            presets=presets,
            overrides=overrides,
            models=model_names,
            gcode_name=gcode_name(model_names, job_id),
        )
        data = config_text.encode("utf-8")  # before any folder exists: no orphan on failure
        self.models_dir(job_id).mkdir(parents=True)
        try:
            self.config(job_id).write_bytes(data)
        except OSError:
            shutil.rmtree(self.folder(job_id), ignore_errors=True)
            raise
        self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def discard(self, job_id: str) -> None:
        self._jobs.pop(job_id, None)
        shutil.rmtree(self.folder(job_id), ignore_errors=True)

    def stats(self, job_id: str) -> GcodeStats:
        path = self.output(job_id)
        try:
            with path.open("rb") as fh:
                size = fh.seek(0, 2)
                fh.seek(max(0, size - _STATS_TAIL_BYTES))
                tail = fh.read().decode("utf-8", errors="replace")
        except OSError:
            return GcodeStats()
        return parse_stats(tail.splitlines())

    def cleanup(self, retention_hours: int) -> int:
        """Deletes finished jobs older than the retention period. Returns how many."""
        if retention_hours <= 0:
            return 0
        limit = self._clock() - timedelta(hours=retention_hours)
        old = [
            j.id
            for j in self._jobs.values()
            if j.is_final and (j.finished_at or j.created_at) < limit
        ]
        for job_id in old:
            self.discard(job_id)
        if old:
            log.info("retention cleanup: removed %d jobs", len(old))
        return len(old)
