"""G-code preview: extrusion paths per layer, encoded as compact binary (pure, D28).

The phone downloads this instead of the G-code and parses no text. Measured comments of
PrusaSlicer 2.9.7: docs/ENGINE.md §3.7.

Format, version 1, little-endian (the frontend decoder in `frontend/viewer/` mirrors it):

    header  magic b"PSGP", u16 version, f32 origin_x, f32 origin_y, f32 step (mm per unit),
            f32 min_x, f32 min_y, f32 max_x, f32 max_y (extrusion bounds, mm; zeros if none),
            u8 type_count, type_count x (u8 length, ASCII name), u32 layer_count
    layer   f32 z, f32 height, u32 path_count
    path    u8 type index, u16 width (µm), u32 vertex_count, vertex_count x (u16 qx, u16 qy)

A vertex is at `origin + q * step` (mm). `step` is 0.01 mm unless the extrusion area is wider than
655.35 mm. Only extruding moves are kept; travel moves are not in version 1 (a later version adds
them as one more type). Paths are split on travel, feature type and width changes.
"""

from __future__ import annotations

import math
import struct
import sys
from array import array
from collections.abc import Iterable
from dataclasses import dataclass, field

MAGIC = b"PSGP"
VERSION = 1
STEP_MM = 0.01
MAX_TYPES = 255
MAX_TYPE_NAME = 64
UNKNOWN_TYPE = "Unknown"
_QMAX = 65535
_ARC_SEGMENT_MM = 0.5
_ARC_SEGMENT_RAD = math.pi / 18
# Enough for the 0.5 mm rule on arcs up to a radius of about 325 mm; longer arcs use longer
# segments (the visible error stays far below a line width).
_ARC_MAX_SEGMENTS = 4096
# Larger values are junk (and would overflow float32): the word is ignored.
_MAX_ABS = 1e9
_EPS = 1e-9


@dataclass
class PreviewPath:
    type_index: int
    width_mm: float
    # Flat x, y pairs in mm (float32 keeps memory low on large G-codes).
    coords: array[float] = field(default_factory=lambda: array("f"))

    @property
    def vertex_count(self) -> int:
        return len(self.coords) // 2


@dataclass
class PreviewLayer:
    z: float
    height: float
    paths: list[PreviewPath] = field(default_factory=list)


@dataclass
class GcodePreview:
    types: list[str]
    layers: list[PreviewLayer]


def _type_name(raw: str) -> str:
    name = "".join(c for c in raw.strip() if " " <= c <= "~")[:MAX_TYPE_NAME]
    return name or UNKNOWN_TYPE


def _float(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and abs(value) <= _MAX_ABS else None


class _Parser:
    def __init__(self) -> None:
        self.x = self.y = self.z = self.e = 0.0
        self.abs_xyz = True
        self.abs_e = True
        self.types: list[str] = []
        self._type_ids: dict[str, int] = {}
        # The current ;TYPE: name; registered on first extrusion, so only used types are listed.
        self.type_name = UNKNOWN_TYPE
        self.width = 0.0
        self.layers: list[PreviewLayer] = []
        self.has_layer_comments = False
        # Paths (with the Z they were extruded at) before the first ;LAYER_CHANGE: the purge line
        # goes to the first layer; without any layer comment they become layers by Z at the end.
        self.pending: list[tuple[float, PreviewPath]] = []
        self.path: PreviewPath | None = None
        self._path_z = 0.0

    def _type(self, name: str) -> int:
        index = self._type_ids.get(name)
        if index is None:
            if len(self.types) >= MAX_TYPES - 1 and name != UNKNOWN_TYPE:
                return self._type(UNKNOWN_TYPE)  # one slot always stays free for it
            index = len(self.types)
            self.types.append(name)
            self._type_ids[name] = index
        return index

    def flush(self) -> None:
        if self.path is not None and self.path.vertex_count > 1:
            if self.layers:
                self.layers[-1].paths.append(self.path)
            else:
                self.pending.append((self._path_z, self.path))
        self.path = None

    def new_layer(self) -> None:
        self.flush()
        layer = PreviewLayer(z=self.z, height=0.0)
        if not self.layers:
            layer.paths.extend(path for _, path in self.pending)
            self.pending = []
        self.layers.append(layer)

    def finish(self) -> list[PreviewLayer]:
        self.flush()
        if self.layers:
            return self.layers
        # G-code without PrusaSlicer layer comments: a new layer whenever the extrusion Z rises
        # (z-hops happen on travel moves, so they do not split layers).
        layers: list[PreviewLayer] = []
        for z, path in self.pending:
            if not layers or z > layers[-1].z + _EPS:
                layers.append(PreviewLayer(z=z, height=0.0))
            layers[-1].paths.append(path)
        return layers

    def comment(self, text: str) -> None:
        if text == "LAYER_CHANGE":
            self.has_layer_comments = True
            self.new_layer()
        elif text.startswith("Z:"):
            z = _float(text[2:])
            if z is not None and self.layers:
                self.layers[-1].z = z
        elif text.startswith("HEIGHT:"):
            h = _float(text[7:])
            if h is not None and h > 0 and self.layers and self.layers[-1].height == 0.0:
                self.layers[-1].height = h
        elif text.startswith("TYPE:"):
            name = _type_name(text[5:])
            if name != self.type_name:
                self.flush()
                self.type_name = name
        elif text.startswith("WIDTH:"):
            w = _float(text[6:])
            if w is not None and w >= 0 and w != self.width:
                self.flush()
                self.width = w

    def _extrude_to(self, points: Iterable[tuple[float, float]]) -> None:
        if not self.layers and self.path is not None and self.z != self._path_z:
            self.flush()  # without layer comments yet, a path keeps one Z
        if self.path is None:
            self.path = PreviewPath(self._type(self.type_name), self.width)
            self.path.coords.extend((self.x, self.y))
            self._path_z = self.z
        for px, py in points:
            self.path.coords.extend((px, py))

    def move(self, words: dict[str, float], arc: int) -> None:
        """arc: 0 for G0/G1, 2 for G2 (clockwise), 3 for G3 (counter-clockwise)."""

        def target(axis: str, current: float) -> float:
            if axis not in words:
                return current
            return words[axis] if self.abs_xyz else current + words[axis]

        nx, ny, nz = target("X", self.x), target("Y", self.y), target("Z", self.z)
        de = 0.0
        if "E" in words:
            # As Klipper: E is absolute only with G90 and M82 (G91 makes it relative too).
            abs_e = self.abs_xyz and self.abs_e
            de = words["E"] - self.e if abs_e else words["E"]
            self.e = words["E"] if abs_e else self.e + words["E"]
        moved = abs(nx - self.x) > _EPS or abs(ny - self.y) > _EPS
        if arc and math.hypot(words.get("I", 0.0), words.get("J", 0.0)) > _EPS:
            moved = True  # a full circle ends where it starts
        self.z = nz
        if de > _EPS and moved:
            points = (
                _arc_points(self.x, self.y, nx, ny, words.get("I", 0.0), words.get("J", 0.0), arc)
                if arc
                else [(nx, ny)]
            )
            self._extrude_to(points)
        elif moved:
            self.flush()
        self.x, self.y = nx, ny

    def set_position(self, words: dict[str, float]) -> None:
        if not words:  # a bare G92 zeroes every axis (Klipper)
            words = {"X": 0.0, "Y": 0.0, "Z": 0.0, "E": 0.0}
        if any(a in words for a in "XYZ"):
            self.flush()
        self.x = words.get("X", self.x)
        self.y = words.get("Y", self.y)
        self.z = words.get("Z", self.z)
        self.e = words.get("E", self.e)

    def home(self, words: dict[str, float]) -> None:
        self.flush()
        axes = [a for a in "XYZ" if a in words] or ["X", "Y", "Z"]  # bare letters count
        for axis in axes:
            setattr(self, axis.lower(), 0.0)

    def line(self, raw: str) -> None:
        code, sep, comment = raw.partition(";")
        if sep and not code.strip():
            self.comment(comment.strip())
            return
        parts = code.partition("*")[0].split()  # "*nn" is a checksum
        if not parts:
            return
        if parts[0][0] == "N" and len(parts) > 1:  # line numbers
            parts = parts[1:]
        cmd = parts[0].upper()
        if cmd[1:].isdigit():
            cmd = cmd[0] + str(int(cmd[1:]))  # G01 is G1
        if cmd in ("G0", "G1", "G2", "G3", "G92", "G28"):
            words: dict[str, float] = {}
            for part in parts[1:]:
                value = 0.0 if len(part) == 1 else _float(part[1:])  # "G28 X": a bare axis
                if value is not None:
                    words[part[0].upper()] = value
            if cmd == "G92":
                self.set_position(words)
            elif cmd == "G28":
                self.home(words)
            else:
                self.move(words, int(cmd[1]) if cmd in ("G2", "G3") else 0)
        elif cmd == "G90":
            self.abs_xyz = True
        elif cmd == "G91":
            self.abs_xyz = False
        elif cmd == "M82":
            self.abs_e = True
        elif cmd == "M83":
            self.abs_e = False


def _arc_points(
    x0: float, y0: float, x1: float, y1: float, i: float, j: float, arc: int
) -> list[tuple[float, float]]:
    """G2/G3 in the I/J form as line points (the end point exact)."""
    cx, cy = x0 + i, y0 + j
    radius = math.hypot(i, j)
    if radius < _EPS:
        return [(x1, y1)]
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    sweep = (a0 - a1) if arc == 2 else (a1 - a0)
    sweep %= 2 * math.pi
    if sweep < _EPS:
        sweep = 2 * math.pi  # same start and end: a full circle
    count = max(
        1,
        math.ceil(sweep * radius / _ARC_SEGMENT_MM),
        math.ceil(sweep / _ARC_SEGMENT_RAD),
    )
    count = min(count, _ARC_MAX_SEGMENTS)
    sign = -1.0 if arc == 2 else 1.0
    points = [
        (
            cx + radius * math.cos(a0 + sign * sweep * k / count),
            cy + radius * math.sin(a0 + sign * sweep * k / count),
        )
        for k in range(1, count)
    ]
    points.append((x1, y1))
    return points


def parse_preview(lines: Iterable[str]) -> GcodePreview:
    """Extrusion paths per layer from plain-text G-code (any line endings)."""
    parser = _Parser()
    for raw in lines:
        parser.line(raw.rstrip("\r\n"))
    return GcodePreview(types=parser.types, layers=parser.finish())


def bounds(preview: GcodePreview) -> tuple[float, float, float, float] | None:
    """(min_x, min_y, max_x, max_y) of every vertex; None without vertices."""
    min_x = min_y = math.inf
    max_x = max_y = -math.inf
    for layer in preview.layers:
        for path in layer.paths:
            xs, ys = path.coords[0::2], path.coords[1::2]
            min_x, max_x = min(min_x, min(xs)), max(max_x, max(xs))
            min_y, max_y = min(min_y, min(ys)), max(max_y, max(ys))
    return None if min_x is math.inf else (min_x, min_y, max_x, max_y)


def _f32(value: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", value))[0])


def encode_preview(preview: GcodePreview) -> bytes:
    """The version 1 binary format described in the module docstring."""
    box = bounds(preview)
    min_x, min_y, max_x, max_y = box if box is not None else (0.0, 0.0, 0.0, 0.0)
    # The decoder reads float32 values: quantize with the same rounded origin and step.
    min_x, min_y = _f32(min_x), _f32(min_y)
    span = max(max_x - min_x, max_y - min_y)
    step = _f32(max(STEP_MM, span / _QMAX))
    while (span / step) > _QMAX:  # float32 rounding made the step slightly too small
        step = _f32(step * (1 + 1e-6))
    out = bytearray(MAGIC)
    out += struct.pack("<H7f", VERSION, min_x, min_y, step, min_x, min_y, max_x, max_y)
    out += struct.pack("<B", len(preview.types))
    for name in preview.types:
        data = name.encode("ascii")
        out += struct.pack("<B", len(data)) + data
    out += struct.pack("<I", len(preview.layers))
    for layer in preview.layers:
        out += struct.pack("<ffI", layer.z, layer.height, len(layer.paths))
        for path in layer.paths:
            width_um = min(_QMAX, max(0, round(path.width_mm * 1000)))
            out += struct.pack("<BHI", path.type_index, width_um, path.vertex_count)
            quantized = array("H")
            coords = path.coords
            for k in range(0, len(coords), 2):
                quantized.append(min(_QMAX, max(0, round((coords[k] - min_x) / step))))
                quantized.append(min(_QMAX, max(0, round((coords[k + 1] - min_y) / step))))
            if sys.byteorder != "little":  # pragma: no cover - the format is little-endian
                quantized.byteswap()
            out += quantized.tobytes()
    return bytes(out)
