"""PrusaSlicer 2.9.7 command-line arguments and result classification (pure).

Measured behaviour behind these rules: docs/ENGINE.md §3.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePath

from pocketslicer.domain.jobs import SliceError

# Exit codes above this value mean the process died from a signal (128 + signal number).
_SIGNAL_EXIT = 128
_MODEL_LOAD_FAILED = "Loading of a model file failed"


def build_slice_args(
    profile: PurePath,
    models: Sequence[PurePath],
    output: PurePath,
    datadir: PurePath,
    threads: int | None = None,
) -> list[str]:
    """Arguments after the binary name for one G-code export.

    Do not break (R11, docs/ENGINE.md §3.1): with several models pass
    `--merge --no-dont-arrange`. Never pass `--merge` alone: 2.9.7 crashes (exit 139).
    Without `--merge`, only the last file ends up in the G-code.
    """
    if not models:
        raise ValueError("at least one model is required")
    args = ["--export-gcode", "--datadir", str(datadir), "--load", str(profile)]
    if len(models) > 1:
        args += ["--merge", "--no-dont-arrange"]
    if threads is not None:
        args += ["--threads", str(threads)]
    args += ["--output", str(output)]
    args += [str(m) for m in models]
    return args


def classify_result(
    exit_code: int | None, timed_out: bool, output_ok: bool, log_tail: str
) -> SliceError | None:
    """Outcome of one CLI run; None means success.

    Do not break (R11): success needs exit 0 AND a usable G-code, because 2.9.7 can exit 0
    without writing one, and exit codes above 128 are crashes.
    """
    if timed_out:
        return SliceError.ENGINE_TIMEOUT
    if exit_code is None or exit_code < 0 or exit_code > _SIGNAL_EXIT:
        return SliceError.ENGINE_CRASH
    if exit_code != 0:
        if _MODEL_LOAD_FAILED in log_tail:
            return SliceError.MODEL_INVALID
        return SliceError.ENGINE_FAILED
    if not output_ok:
        return SliceError.NO_OUTPUT
    return None
