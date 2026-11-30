"""Slicing jobs: states, error codes and allowed transitions (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class JobState(StrEnum):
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


class InvalidTransitionError(Exception):
    """A job was moved to a state it cannot reach from its current one."""


_ALLOWED: dict[JobState, frozenset[JobState]] = {
    JobState.QUEUED: frozenset({JobState.SLICING, JobState.ERROR}),
    JobState.SLICING: frozenset({JobState.DONE, JobState.ERROR}),
    JobState.DONE: frozenset(),
    JobState.ERROR: frozenset(),
}


@dataclass
class Job:
    """One slicing request. Timestamps are timezone-aware UTC."""

    id: str
    created_at: datetime
    presets: dict[str, str]  # preset type -> preset name (D22)
    overrides: dict[str, str]  # parameter -> value, already validated (D23, D24)
    models: list[str]
    gcode_name: str
    state: JobState = JobState.QUEUED
    error: SliceError | None = None
    finished_at: datetime | None = field(default=None)

    def _move(self, target: JobState) -> None:
        if target not in _ALLOWED[self.state]:
            raise InvalidTransitionError(f"{self.state} -> {target}")
        self.state = target

    def start(self) -> None:
        self._move(JobState.SLICING)

    def finish(self, now: datetime) -> None:
        self._move(JobState.DONE)
        self.finished_at = now

    def fail(self, error: SliceError, now: datetime) -> None:
        self._move(JobState.ERROR)
        self.error = error
        self.finished_at = now

    @property
    def is_final(self) -> bool:
        return self.state in (JobState.DONE, JobState.ERROR)
