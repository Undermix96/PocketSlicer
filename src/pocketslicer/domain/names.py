"""Safe file names for uploaded models and generated G-code (pure).

Names come from user uploads, so they are reduced to a small safe alphabet before they touch the
disk or the CLI. PrusaSlicer also uses the model file name as the object name in the G-code.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

MODEL_EXTENSIONS = frozenset({".stl", ".3mf"})
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_STEM = 80


def model_extension(filename: str) -> str | None:
    """Lower-case extension if it is a supported model type, else None."""
    dot = filename.rfind(".")
    if dot <= 0:
        return None
    ext = filename[dot:].lower()
    return ext if ext in MODEL_EXTENSIONS else None


def safe_stem(filename: str) -> str:
    """Stem of a user file name reduced to [A-Za-z0-9._-], never empty or hidden."""
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    dot = base.rfind(".")
    stem = base[:dot] if dot > 0 else base
    stem = _UNSAFE.sub("_", stem).strip("._-")[:_MAX_STEM]
    return stem or "model"


def unique_model_names(filenames: Iterable[str]) -> list[str]:
    """Safe, unique on-disk names (stem + lower-case extension) in upload order."""
    used: set[str] = set()
    result: list[str] = []
    for filename in filenames:
        ext = model_extension(filename)
        if ext is None:
            raise ValueError("unsupported model type")
        stem = safe_stem(filename)
        candidate = f"{stem}{ext}"
        counter = 2
        while candidate.lower() in used:
            candidate = f"{stem}_{counter}{ext}"
            counter += 1
        used.add(candidate.lower())
        result.append(candidate)
    return result


def gcode_name(model_names: list[str], job_id: str) -> str:
    """G-code file name shown to the user and sent to the printer."""
    first = safe_stem(model_names[0]) if model_names else "plate"
    extra = f"_plus{len(model_names) - 1}" if len(model_names) > 1 else ""
    return f"{first}{extra}_{job_id[:8]}.gcode"
