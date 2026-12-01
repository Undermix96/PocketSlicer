"""Slicing jobs: states, error codes and allowed transitions (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class JobState(StrEnum):
    """D27: a job is prepared (models converted, plate arranged), then sliced, possibly again."""

    PREPARING = "preparing"  # engine conversion and/or arrangement running or waiting
    READY = "ready"  # plate arranged (or refused with a plate error); settings can change
    QUEUED = "queued"
    SLICING = "slicing"
    DONE = "done"
    ERROR = "error"


class SliceError(StrEnum):
    """Why a slice failed. Stable codes: the UI translates them (D18)."""

    MODEL_INVALID = "model_invalid"
    ENGINE_CRASH = "engine_crash"
    ENGINE_TIMEOUT = "engine_timeout"
    NO_OUTPUT = "no_output"
    ENGINE_FAILED = "engine_failed"
    # PrusaSlicer refused the settings or the plate (D26), e.g. layer height above the nozzle.
    SLICE_REJECTED = "slice_rejected"


class InvalidTransitionError(Exception):
    """A job was moved to a state it cannot reach from its current one."""


_ALLOWED: dict[JobState, frozenset[JobState]] = {
    JobState.PREPARING: frozenset({JobState.READY, JobState.ERROR}),
    JobState.READY: frozenset({JobState.PREPARING, JobState.QUEUED}),
    JobState.QUEUED: frozenset({JobState.SLICING, JobState.ERROR}),
    JobState.SLICING: frozenset({JobState.DONE, JobState.ERROR}),
    # New settings after a slice: arrange again and re-slice without re-uploading.
    JobState.DONE: frozenset({JobState.PREPARING}),
    JobState.ERROR: frozenset({JobState.PREPARING}),
}
_BUSY = frozenset({JobState.PREPARING, JobState.QUEUED, JobState.SLICING})


@dataclass
class Job:
    """One upload and its slices. Timestamps are timezone-aware UTC."""

    id: str
    created_at: datetime
    presets: dict[str, str]  # preset type -> preset name (D22)
    overrides: dict[str, str]  # parameter -> value, already validated (D23, D24)
    models: list[str]
    gcode_name: str
    # The job config values the arrangement needs (domain.plate.PLATE_KEYS), D27.
    plate_settings: dict[str, str] = field(default_factory=dict)
    state: JobState = JobState.PREPARING
    error: SliceError | None = None
    # The engine's own reason, sanitized and untranslated (D26); only for SLICE_REJECTED.
    error_detail: str | None = None
    # Why the parts cannot be arranged with these settings (domain.plate.PlateError code).
    plate_error: str | None = None
    # True once the engine converted the models: settings can change without a new upload.
    prepared: bool = False
    # Grows with every new arrangement: cached viewer files carry it in their name, so a file
    # written late for an older plate is never served for the new one (independent review).
    generation: int = 0
    finished_at: datetime | None = field(default=None)
    updated_at: datetime | None = field(default=None)

    def _move(self, target: JobState) -> None:
        if target not in _ALLOWED[self.state]:
            raise InvalidTransitionError(f"{self.state} -> {target}")
        if target is JobState.PREPARING and self.state is JobState.ERROR and not self.prepared:
            raise InvalidTransitionError("the models were never converted")
        self.state = target

    def rearrange(self, now: datetime) -> None:
        """New settings: back to preparing (keeps the converted models)."""
        self._move(JobState.PREPARING)
        self.generation += 1
        self.error = None
        self.error_detail = None
        self.plate_error = None
        self.finished_at = None
        self.updated_at = now

    def ready(self, now: datetime, plate_error: str | None = None) -> None:
        self._move(JobState.READY)
        self.prepared = True
        self.plate_error = plate_error
        self.updated_at = now

    @property
    def sliceable(self) -> bool:
        return self.state is JobState.READY and self.plate_error is None

    def queue(self, now: datetime) -> None:
        if not self.sliceable:
            raise InvalidTransitionError(f"{self.state} with plate error {self.plate_error}")
        self._move(JobState.QUEUED)
        self.updated_at = now

    def start(self) -> None:
        self._move(JobState.SLICING)

    def finish(self, now: datetime) -> None:
        self._move(JobState.DONE)
        self.finished_at = now
        self.updated_at = now

    def fail(self, error: SliceError, now: datetime, detail: str | None = None) -> None:
        self._move(JobState.ERROR)
        self.error = error
        self.error_detail = detail
        self.finished_at = now
        self.updated_at = now

    @property
    def is_final(self) -> bool:
        return self.state in (JobState.DONE, JobState.ERROR)

    @property
    def is_busy(self) -> bool:
        """The worker has work queued or running for this job."""
        return self.state in _BUSY

    def last_activity(self) -> datetime:
        return self.updated_at or self.finished_at or self.created_at
