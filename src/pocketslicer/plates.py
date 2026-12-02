"""Plate files of a job: arrange the engine's 3MF and build the viewer files (D27, D28).

Reads and writes the job folder; the rules are in `domain/plate.py` and
`domain/gcode_preview.py`. CPU-bound: callers run these in a thread.
"""

from __future__ import annotations

import uuid
import zipfile
from collections.abc import Mapping
from pathlib import Path

from pocketslicer.domain.gcode_preview import encode_preview, parse_preview
from pocketslicer.domain.plate import (
    PlateError,
    PlateRejectedError,
    arrange_model,
    encode_mesh,
    parse_model,
    with_transforms,
)

MODEL_PART = "3D/3dmodel.model"
# A 3MF model part larger than this is refused (a 480k-triangle part is about 39 MB). D55.
MAX_MODEL_PART_BYTES = 512 << 20
# An uploaded 3MF is refused before the engine opens it above these (zip bombs, S7, D55).
MAX_UPLOAD_3MF_ENTRIES = 10_000
MAX_UPLOAD_3MF_BYTES = 512 << 20


def _tmp(path: Path) -> Path:
    # Unique per call: two requests may build the same cached file at once.
    return path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = _tmp(path)
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_model_part(model_3mf: Path) -> bytes:
    try:
        with zipfile.ZipFile(model_3mf) as archive:
            info = archive.getinfo(MODEL_PART)
            if info.file_size > MAX_MODEL_PART_BYTES:
                raise PlateRejectedError(PlateError.MODEL_INVALID)
            return archive.read(info)
    except (KeyError, zipfile.BadZipFile) as exc:
        raise PlateRejectedError(PlateError.MODEL_INVALID) from exc


def upload_within_limits(path: Path) -> bool:
    """False for an uploaded 3MF with too many entries or too much data once unpacked (D55).

    Only the archive directory is read. A file that is not a readable zip passes: the engine
    reports it as an invalid model with its own reason.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile, OSError, ValueError:
        return True
    if len(entries) > MAX_UPLOAD_3MF_ENTRIES:
        return False
    return sum(info.file_size for info in entries) <= MAX_UPLOAD_3MF_BYTES


def build_plate(
    model_3mf: Path, plate_3mf: Path, mesh: Path, settings: Mapping[str, str]
) -> PlateError | None:
    """Arranges the parts and writes the plate 3MF and the viewer mesh.

    Returns the plate error, if any; then no plate file is left, so a stale plate can never be
    sliced or shown. Raises OSError on disk problems.
    """
    for path in (plate_3mf, mesh):
        path.unlink(missing_ok=True)
    try:
        xml = _read_model_part(model_3mf)
        model = parse_model(xml)
        arranged = arrange_model(model, settings)
        new_xml = with_transforms(xml, [item.transform for item in arranged.items])
    except PlateRejectedError as exc:
        return exc.code
    except ValueError:
        # The rewrite refuses what it cannot splice safely (prefixed tags, a DOCTYPE): the
        # model is unusable, not an engine failure.
        return PlateError.MODEL_INVALID
    tmp = _tmp(plate_3mf)
    try:
        with zipfile.ZipFile(model_3mf) as src, zipfile.ZipFile(tmp, "w") as dst:
            for info in src.infolist():
                data = new_xml if info.filename == MODEL_PART else src.read(info)
                dst.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=1)
        tmp.replace(plate_3mf)
    finally:
        tmp.unlink(missing_ok=True)
    _atomic_write(mesh, encode_mesh(arranged))
    return None


def ensure_mesh(plate_3mf: Path, mesh: Path) -> bool:
    """Rebuilds the viewer mesh from the plate when missing (derived data, D28)."""
    if mesh.is_file():
        return True
    if not plate_3mf.is_file():
        return False
    try:
        model = parse_model(_read_model_part(plate_3mf))
    except PlateRejectedError:
        return False
    _atomic_write(mesh, encode_mesh(model))
    return True


def ensure_preview(gcode: Path, preview: Path) -> bool:
    """Builds the G-code preview once and keeps it in the job folder (D28)."""
    if preview.is_file():
        return True
    if not gcode.is_file():
        return False
    with gcode.open(encoding="ascii", errors="replace", newline="") as fh:
        data = encode_preview(parse_preview(fh))
    _atomic_write(preview, data)
    return True
