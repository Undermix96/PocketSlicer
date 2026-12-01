"""PrusaSlicer 2.9.7 command-line arguments and result classification (pure).

Measured behaviour behind these rules: docs/ENGINE.md §3.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePath

from pocketslicer.domain.jobs import SliceError

# Exit codes above this value mean the process died from a signal (128 + signal number).
_SIGNAL_EXIT = 128
_MODEL_LOAD_FAILED = "Loading of a model file failed"
# Exit 1 while loading or validating the job config (docs/ENGINE.md §3.6).
_CONFIG_REJECTED = (
    "The composite configation is not valid",  # sic, PrusaSlicer 2.9.7
    "Invalid value provided for parameter",
    "Failed loading configuration file",
)
_PROGRESS = re.compile(r"^\d+ => ")
_BOOST_PREFIX = re.compile(r"^(\[[^\]]*\]\s*){1,3}")
# A path in quotes runs to the closing quote (it may hold spaces); an unquoted one starts a word
# (so "mm/s" or "and/or" stay as they are) and runs to the next blank.
# A lone "/" between blanks is not a path.
_PATH = re.compile(
    r"\"(?:[A-Za-z]:)?[\\/][^\"]*\"|'(?:[A-Za-z]:)?[\\/][^']*'"
    r"|(?<!\w)(?:[A-Za-z]:)?[\\/][^\s\"']+"
)
_MAX_REASON = 300


def build_prepare_args(
    models: Sequence[PurePath], output: PurePath, datadir: PurePath
) -> list[str]:
    """Arguments that convert the uploads into one 3MF, file coordinates kept (D27).

    Measured on 2.9.7 (docs/ENGINE.md §3.7): `--merge --dont-arrange --export-3mf` keeps every part
    and the transforms of input 3MFs, and does not arrange. No config is loaded: the 3MF carries
    no print settings, so the job config always decides.
    """
    if not models:
        raise ValueError("at least one model is required")
    args = ["--export-3mf", "--datadir", str(datadir), "--merge", "--dont-arrange"]
    args += ["--output", str(output)]
    args += [str(m) for m in models]
    return args


def build_slice_args(
    profile: PurePath,
    plate: PurePath,
    output: PurePath,
    datadir: PurePath,
    threads: int | None = None,
) -> list[str]:
    """Arguments after the binary name for one G-code export of the arranged plate.

    Do not break (D27): always `--dont-arrange`, so the engine prints the plate the viewer
    showed; never `--merge` (the plate is one 3MF, and `--merge` on a slice can crash 2.9.7, R11).
    """
    args = ["--export-gcode", "--datadir", str(datadir), "--load", str(profile), "--dont-arrange"]
    if threads is not None:
        args += ["--threads", str(threads)]
    args += ["--output", str(output), str(plate)]
    return args


def _path_placeholder(match: re.Match[str]) -> str:
    """`<path>`, keeping the punctuation that followed the path ("/x/a.stl: failed")."""
    text = match.group().rstrip("\"'")
    trailing = text[len(text.rstrip(":.,;)")) :]
    return "<path>" + trailing


def engine_reason(log_tail: str, model_names: Sequence[str] = ()) -> str | None:
    """The engine's last meaningful message, safe to show and to log (D26).

    Progress lines and the export notice are skipped. Paths become `<path>`. Model file names, and
    their G-code label form (`cube.stl` -> `cube_stl`), become `<model>`, so the text holds no
    personal data (owner rule: logs never contain file names). Bare stems are not replaced: a model
    named `Layer.stl` must not turn "Layer height" into "<model> height" (independent review).
    """
    names_re = _model_names_re(model_names)
    for raw in reversed(log_tail.splitlines()):
        # Control characters become blanks (not removed): "file\t/data/x" must keep the path
        # separate so it is still recognised as one (independent review).
        line = "".join(c if c.isprintable() else " " for c in raw).strip()
        line = _BOOST_PREFIX.sub("", line).strip()
        if not line or _PROGRESS.match(line) or line.startswith("Slicing result exported"):
            continue
        line = _PATH.sub(_path_placeholder, line)
        if names_re is not None:
            # One pass, so a placeholder is never matched again ("model.stl" -> "<model>").
            line = names_re.sub("<model>", line)
        return line[:_MAX_REASON]
    return None


def _model_names_re(model_names: Sequence[str]) -> re.Pattern[str] | None:
    tokens = {t for name in model_names if name for t in (name, name.replace(".", "_"))}
    if not tokens:
        return None
    alternation = "|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True))
    return re.compile(rf"(?<![\w.\-])(?:{alternation})(?![\w\-])", re.IGNORECASE)


def classify_result(
    exit_code: int | None, timed_out: bool, output_ok: bool, log_tail: str
) -> SliceError | None:
    """Outcome of one CLI run; None means success.

    Do not break (R11): success needs exit 0 AND a usable G-code, because 2.9.7 can exit 0
    without writing one, and exit codes above 128 are crashes. Exit 0 without G-code but with a
    message is a refusal of the settings or the plate (D26, docs/ENGINE.md §3.6).
    """
    if timed_out:
        return SliceError.ENGINE_TIMEOUT
    if exit_code is None or exit_code < 0 or exit_code > _SIGNAL_EXIT:
        return SliceError.ENGINE_CRASH
    if exit_code != 0:
        if _MODEL_LOAD_FAILED in log_tail:
            return SliceError.MODEL_INVALID
        if any(marker in log_tail for marker in _CONFIG_REJECTED):
            return SliceError.SLICE_REJECTED
        return SliceError.ENGINE_FAILED
    if not output_ok:
        return SliceError.SLICE_REJECTED if engine_reason(log_tail) else SliceError.NO_OUTPUT
    return None
