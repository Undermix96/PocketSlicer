"""SlicerEngine adapter for the PrusaSlicer 2.9.7 console binary.

Do not break (D12): PrusaSlicer runs only as a separate process through its CLI.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Sequence
from pathlib import Path

from pocketslicer.domain.cli_args import build_slice_args, classify_result, engine_reason
from pocketslicer.domain.jobs import SliceError
from pocketslicer.ports import SliceOutcome

log = logging.getLogger(__name__)

_LOG_TAIL_BYTES = 4000
_GCODE_PROBE_BYTES = 1 << 20


def gcode_is_usable(path: Path) -> bool:
    """True if the file exists, is non-empty and has at least one G1 move near its start."""
    try:
        with path.open("rb") as fh:
            head = fh.read(_GCODE_PROBE_BYTES)
    except OSError:
        return False
    return head.startswith(b"G1 ") or b"\nG1 " in head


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

    async def slice(
        self, profile: Path, models: Sequence[Path], output: Path, workdir: Path
    ) -> SliceOutcome:
        datadir = workdir / "prusaslicer-datadir"
        datadir.mkdir(parents=True, exist_ok=True)
        args = build_slice_args(profile, models, output, datadir, self._threads)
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
        seconds = time.monotonic() - start
        log_tail = out[-_LOG_TAIL_BYTES:].decode("utf-8", errors="replace")
        # The engine output may name user files: write it next to the job, never to the app log.
        (workdir / "engine.log").write_text(log_tail, encoding="utf-8")
        exit_code = proc.returncode
        error = classify_result(exit_code, timed_out, gcode_is_usable(output), log_tail)
        if error is None:
            log.info("slice done: models=%d exit=%s seconds=%.1f", len(models), exit_code, seconds)
            return SliceOutcome(error=None, exit_code=exit_code, seconds=seconds)
        # The reason is sanitized (no paths, no file names), so it may go to the app log (D26).
        # Do not break: a 3MF names its objects freely inside the file (even personal names) and
        # the engine quotes them, so for 3MF jobs the reason is shown to the user but not logged.
        reason = engine_reason(log_tail, [m.name for m in models])
        has_3mf = any(m.suffix.lower() == ".3mf" for m in models)
        log.warning(
            "slice failed: error=%s models=%d exit=%s timed_out=%s seconds=%.1f reason=%s",
            error.value,
            len(models),
            exit_code,
            timed_out,
            seconds,
            "withheld (3mf)" if has_3mf and reason else reason or "none",
        )
        detail = reason if error is SliceError.SLICE_REJECTED else None
        return SliceOutcome(error=error, exit_code=exit_code, seconds=seconds, detail=detail)
