"""Job registry (in memory) and job folders on disk.

Layout: <DATA_DIR>/jobs/<job id>/{models/, config.ini, model.3mf, plate.3mf, plate.mesh,
output.gcode, preview.bin, engine.log, engine-prepare.log, prusaslicer-datadir/}.
`config.ini` is the merged job config (D22); `model.3mf` the engine's conversion of the uploads,
`plate.3mf` the arranged plate that is sliced (D27); `plate.mesh` and `preview.bin` are cached
viewer data (D28), rebuilt when missing.
Job state lives in memory only: after a restart the old folders are removed (prototype, P2).
Retention (D16): jobs with no work running whose last activity is older than RETENTION_HOURS
are deleted; 0 disables cleanup.
"""

from __future__ import annotations

import contextlib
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

    def model_3mf(self, job_id: str) -> Path:
        return self.folder(job_id) / "model.3mf"

    def plate(self, job_id: str) -> Path:
        return self.folder(job_id) / "plate.3mf"

    def _generation(self, job_id: str) -> int:
        job = self._jobs.get(job_id)
        return job.generation if job is not None else 0

    def mesh(self, job_id: str) -> Path:
        """Cached viewer mesh of the current plate (named by the job generation)."""
        return self.folder(job_id) / f"plate-{self._generation(job_id)}.mesh"

    def preview(self, job_id: str) -> Path:
        """Cached G-code preview of the current slice (named by the job generation)."""
        return self.folder(job_id) / f"preview-{self._generation(job_id)}.bin"

    def create(
        self,
        presets: dict[str, str],
        overrides: dict[str, str],
        model_names: list[str],
        config_text: str,
        plate_settings: dict[str, str] | None = None,
    ) -> Job:
        """Registers a job, creates its folder and writes its config (D22)."""
        job_id = uuid.uuid4().hex
        now = self._clock()
        job = Job(
            id=job_id,
            created_at=now,
            presets=presets,
            overrides=overrides,
            models=model_names,
            gcode_name=gcode_name(model_names, job_id),
            plate_settings=dict(plate_settings or {}),
            updated_at=now,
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

    def update_config(
        self,
        job: Job,
        presets: dict[str, str],
        overrides: dict[str, str],
        config_text: str,
        plate_settings: dict[str, str],
    ) -> None:
        """New settings for a prepared job: writes the config, drops the old slice (D27).

        The caller moves the job back to preparing, which starts a new generation. Raises
        OSError; then the job and its config are unchanged.
        """
        path = self.config(job.id)
        tmp = path.with_name("config.ini.tmp")
        try:
            tmp.write_bytes(config_text.encode("utf-8"))
            tmp.replace(path)
        except OSError:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise
        # Only once the new config is in place: the old G-code is never downloadable again
        # (the job leaves `done`), and the worker removes it before slicing in any case (R11).
        with contextlib.suppress(OSError):
            self.output(job.id).unlink(missing_ok=True)
        # Old cached viewer files are never served again (other generation); remove them if
        # possible, a late write is removed next time or with the job.
        for pattern in ("plate-*.mesh", "preview-*.bin"):
            for stale in self.folder(job.id).glob(pattern):
                with contextlib.suppress(OSError):
                    stale.unlink()
        job.presets = presets
        job.overrides = overrides
        job.plate_settings = dict(plate_settings)

    def usage_bytes(self) -> int:
        """Bytes of all job folders, for the MAX_DATA_MB cap (D55)."""
        total = 0
        for path in self._root.rglob("*"):
            with contextlib.suppress(OSError):
                if path.is_file() and not path.is_symlink():
                    total += path.stat().st_size
        return total

    def sweep_stale_views(self) -> int:
        """Removes cached viewer files of older generations of idle jobs (S8, D55).

        `update_config` removes them too, but a request that was still building one can leave it
        behind. The current generation's files are kept. Returns how many were removed.
        """
        removed = 0
        for job in list(self._jobs.values()):
            if job.is_busy:
                continue
            keep = {self.mesh(job.id).name, self.preview(job.id).name}
            for pattern in ("plate-*.mesh", "preview-*.bin"):
                for path in self.folder(job.id).glob(pattern):
                    if path.name in keep:
                        continue
                    with contextlib.suppress(OSError):
                        path.unlink()
                        removed += 1
        return removed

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
        """Deletes idle jobs whose last activity is older than the retention period.

        Jobs with work queued or running are never removed. Returns how many were deleted.
        """
        if retention_hours <= 0:
            return 0
        limit = self._clock() - timedelta(hours=retention_hours)
        old = [j.id for j in self._jobs.values() if not j.is_busy and j.last_activity() < limit]
        for job_id in old:
            self.discard(job_id)
        if old:
            log.info("retention cleanup: removed %d jobs", len(old))
        return len(old)
