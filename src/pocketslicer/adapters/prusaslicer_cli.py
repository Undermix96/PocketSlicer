"""SlicerEngine adapter for the PrusaSlicer 2.9.7 console binary.

Do not break (D12): PrusaSlicer runs only as a separate process through its CLI.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath

from pocketslicer.domain.cli_args import (
    build_prepare_args,
    build_slice_args,
    classify_result,
    engine_reason,
)
from pocketslicer.domain.jobs import SliceError
from pocketslicer.ports import SliceOutcome

log = logging.getLogger(__name__)

_LOG_TAIL_BYTES = 4000
_GCODE_PROBE_BYTES = 1 << 20
MODEL_PART = "3D/3dmodel.model"


def gcode_is_usable(path: Path) -> bool:
    """True if the file exists, is non-empty and has at least one G1 move near its start."""
    try:
        with path.open("rb") as fh:
            head = fh.read(_GCODE_PROBE_BYTES)
    except OSError:
        return False
    return head.startswith(b"G1 ") or b"\nG1 " in head


def plate_is_usable(path: Path) -> bool:
    """True if the file is a zip with the 3MF model part (the engine wrote a whole 3MF)."""
    try:
        with zipfile.ZipFile(path) as archive:
            return MODEL_PART in archive.namelist()
    except OSError, zipfile.BadZipFile:
        return False


@dataclass(frozen=True)
class _Run:
    exit_code: int | None
    timed_out: bool
    log_tail: str
    seconds: float


class PrusaSlicerCli:
    def __init__(
        self,
        command: Sequence[str] = ("prusa-slicer",),
        timeout_s: float = 600,
        threads: int | None = None,
    ) -> None:
        self._command = list(command)
        self._timeout_s = timeout_s
        self._threads = threads

    async def _run(self, args: Sequence[str], workdir: Path, log_name: str) -> _Run:
        start = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *self._command,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=workdir,
        )
        timed_out = False
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), self._timeout_s)
        except TimeoutError:
            timed_out = True
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            out, _ = await proc.communicate()
        except BaseException:
            # Cancelled (shutdown): never leave the engine running.
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            raise
        log_tail = out[-_LOG_TAIL_BYTES:].decode("utf-8", errors="replace")
        # The engine output may name user files: write it next to the job, never to the app log.
        (workdir / log_name).write_text(log_tail, encoding="utf-8")
        return _Run(proc.returncode, timed_out, log_tail, time.monotonic() - start)

    def _outcome(
        self, action: str, run: _Run, output_ok: bool, model_names: Sequence[str]
    ) -> SliceOutcome:
        error = classify_result(run.exit_code, run.timed_out, output_ok, run.log_tail)
        if error is None:
            log.info(
                "%s done: models=%d exit=%s seconds=%.1f",
                action,
                len(model_names),
                run.exit_code,
                run.seconds,
            )
            return SliceOutcome(error=None, exit_code=run.exit_code, seconds=run.seconds)
        # The reason is sanitized (no paths, no file names), so it may go to the app log (D26).
        # Do not break: a 3MF names its objects freely inside the file (even personal names) and
        # the engine quotes them, so for 3MF jobs the reason is shown to the user but not logged.
        reason = engine_reason(run.log_tail, model_names)
        has_3mf = any(PurePath(m).suffix.lower() == ".3mf" for m in model_names)
        log.warning(
            "%s failed: error=%s models=%d exit=%s timed_out=%s seconds=%.1f reason=%s",
            action,
            error.value,
            len(model_names),
            run.exit_code,
            run.timed_out,
            run.seconds,
            "withheld (3mf)" if has_3mf and reason else reason or "none",
        )
        detail = reason if error is SliceError.SLICE_REJECTED else None
        return SliceOutcome(
            error=error, exit_code=run.exit_code, seconds=run.seconds, detail=detail
        )

    def _datadir(self, workdir: Path) -> Path:
        datadir = workdir / "prusaslicer-datadir"
        datadir.mkdir(parents=True, exist_ok=True)
        return datadir

    async def prepare(self, models: Sequence[Path], output: Path, workdir: Path) -> SliceOutcome:
        """The uploads as one 3MF with their file coordinates (D27)."""
        args = build_prepare_args(models, output, self._datadir(workdir))
        run = await self._run(args, workdir, "engine-prepare.log")
        return self._outcome("prepare", run, plate_is_usable(output), [m.name for m in models])

    async def slice(
        self,
        profile: Path,
        plate: Path,
        output: Path,
        workdir: Path,
        model_names: Sequence[str] = (),
    ) -> SliceOutcome:
        """G-code of the arranged plate, never re-arranged (D27).

        `model_names` are the uploaded file names: the engine quotes them (they are the object
        names in the plate), so they are replaced in the reason (D26).
        """
        args = build_slice_args(profile, plate, output, self._datadir(workdir), self._threads)
        run = await self._run(args, workdir, "engine.log")
        return self._outcome("slice", run, gcode_is_usable(output), model_names)
