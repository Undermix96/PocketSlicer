"""Interfaces the application needs from external systems (D12: one adapter per provider)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pocketslicer.domain.jobs import SliceError


@dataclass(frozen=True)
class SliceOutcome:
    error: SliceError | None
    exit_code: int | None
    seconds: float
    # Sanitized engine reason (D26); set only for SliceError.SLICE_REJECTED.
    detail: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class SlicerEngine(Protocol):
    async def prepare(
        self, models: Sequence[Path], output: Path, workdir: Path
    ) -> SliceOutcome: ...

    async def slice(
        self,
        profile: Path,
        plate: Path,
        output: Path,
        workdir: Path,
        model_names: Sequence[str] = (),
    ) -> SliceOutcome: ...


class SendError(StrEnum):
    """Why sending to the printer failed. Stable codes: the UI translates them (D18)."""

    NOT_CONFIGURED = "printer_not_configured"
    UNREACHABLE = "printer_unreachable"
    AUTH_FAILED = "printer_auth_failed"
    CHECKSUM_MISMATCH = "printer_checksum_mismatch"
    REJECTED = "printer_rejected"
    SERVER_ERROR = "printer_server_error"


@dataclass(frozen=True)
class UploadOutcome:
    error: SendError | None
    print_started: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None


class PrinterHost(Protocol):
    async def upload(self, gcode: Path, remote_name: str, start_print: bool) -> UploadOutcome: ...
