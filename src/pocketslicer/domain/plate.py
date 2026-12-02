"""The plate: parts read from the engine's 3MF, arranged on the bed, encoded for the viewer (pure).

D27: the engine converts the uploads into one 3MF (`--merge --dont-arrange --export-3mf`); this
module arranges the parts by changing only the translation of each `<item>` transform, and the
engine slices that plate with `--dont-arrange`. D28: the viewer gets a compact binary mesh.
Measured 3MF layout of 2.9.7: docs/ENGINE.md §3.7.

Mesh format, version 1, little-endian (mirrored by the frontend decoder):

    header  magic b"PSPM", u16 version, u32 part_count
    part    u32 vertex_count, u32 triangle_count,
            vertex_count x (f32 x, f32 y, f32 z)   world coordinates (plate transform applied), mm
            triangle_count x (u32 a, u32 b, u32 c) vertex indices within the part
"""

from __future__ import annotations

import html
import io
import math
import re
import struct
import sys

# The XML is written by the engine itself (D27: every upload is re-exported by the engine), and
# expat bounds entity expansion; parsed iteratively, elements cleared as they are read.
import xml.etree.ElementTree as ET
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from xml.parsers import expat

MESH_MAGIC = b"PSPM"
MESH_VERSION = 1
# Job config keys the arrangement reads (kept on the job, D27).
PLATE_KEYS = (
    "bed_shape",
    "max_print_height",
    "brim_type",
    "brim_width",
    "brim_separation",
    "complete_objects",
    "extruder_clearance_radius",
)
# PrusaSlicer's default distance between arranged parts (`duplicate_distance`), mm.
DEFAULT_SPACING_MM = 6.0
_MAX_COMPONENT_DEPTH = 8
_EPS = 1e-6
_NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
# A whole start tag from its "<": quoted values may hold ">" (S9, D55).
_START_TAG = re.compile(rb"""<[^\s/>]+(?:[^>"']|"[^"]*"|'[^']*')*>""")
_CORE_ITEM = _NS[1:-1] + " item"
# One attribute of a tag, read in sequence so text inside a quoted value is never taken for
# another attribute (independent review): whitespace, name, "=", quoted value.
_ATTRIBUTE = re.compile(rb"""(\s+)([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*')""")

# 3x4 affine matrix in 3MF order: m00 m01 m02 m10 m11 m12 m20 m21 m22 m30 m31 m32,
# where a point p maps to (p.x*m00 + p.y*m10 + p.z*m20 + m30, ...).
Matrix = tuple[float, float, float, float, float, float, float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)


class PlateError(StrEnum):
    """Stable codes (D18); the UI translates them."""

    MODEL_INVALID = "model_invalid"  # the engine's 3MF has no usable part
    MODEL_TOO_LARGE = "model_too_large"  # one part is larger than the bed
    MODEL_TOO_TALL = "model_too_tall"  # one part is taller than the printer allows
    PLATE_FULL = "plate_full"  # the parts do not fit the bed together
    BED_INVALID = "bed_invalid"  # the printer preset has no usable bed_shape


class PlateRejectedError(Exception):
    def __init__(self, code: PlateError) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass
class Mesh:
    vertices: array[float] = field(default_factory=lambda: array("f"))  # x, y, z
    triangles: array[int] = field(default_factory=lambda: array("I"))  # a, b, c


@dataclass
class Item:
    """One placed part: an object of the 3MF and its transform."""

    object_id: str
    transform: Matrix


@dataclass
class PlateModel:
    meshes: dict[str, Mesh]
    components: dict[str, list[tuple[str, Matrix]]]
    items: list[Item]


@dataclass(frozen=True)
class Box:
    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def depth(self) -> float:
        return self.max_y - self.min_y

    @property
    def height(self) -> float:
        return self.max_z - self.min_z


def is_printable(value: str | None) -> bool:
    """3MF `printable` attribute: only "0" and "false" mean no (the default is yes).

    Do not break: `parse_model` and `with_transforms` must agree, or transforms land on the
    wrong items (independent review).
    """
    return value is None or value.strip().lower() not in ("0", "false")


def parse_matrix(text: str | None) -> Matrix:
    if not text:
        return IDENTITY
    values = [float(v) for v in text.split()]
    if len(values) != 12 or not all(math.isfinite(v) for v in values):
        raise PlateRejectedError(PlateError.MODEL_INVALID)
    return (
        values[0], values[1], values[2], values[3], values[4], values[5],
        values[6], values[7], values[8], values[9], values[10], values[11],
    )  # fmt: skip


def multiply(inner: Matrix, outer: Matrix) -> Matrix:
    """The transform that applies `inner` first, then `outer`."""
    a, b = inner, outer
    r = [0.0] * 12
    for row in range(4):
        ia = (a[row * 3], a[row * 3 + 1], a[row * 3 + 2]) if row < 3 else (a[9], a[10], a[11])
        for col in range(3):
            value = ia[0] * b[col] + ia[1] * b[3 + col] + ia[2] * b[6 + col]
            if row == 3:
                value += b[9 + col]
            r[row * 3 + col] = value
    return (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], r[11])


def _local(tag: str) -> str:
    return tag.removeprefix(_NS)


def parse_model(xml: bytes) -> PlateModel:
    """Objects, components and build items of a 3MF model part (`3D/3dmodel.model`)."""
    meshes: dict[str, Mesh] = {}
    components: dict[str, list[tuple[str, Matrix]]] = {}
    items: list[Item] = []
    current: str | None = None
    mesh: Mesh | None = None
    try:
        for event, el in ET.iterparse(io.BytesIO(xml), events=("start", "end")):  # noqa: S314
            tag = _local(el.tag)
            if event == "start":
                if tag == "object":
                    current = el.get("id")
                elif tag == "mesh" and current is not None:
                    mesh = Mesh()
                continue
            if tag == "vertex" and mesh is not None:
                mesh.vertices.extend(
                    (float(el.get("x", "")), float(el.get("y", "")), float(el.get("z", "")))
                )
            elif tag == "triangle" and mesh is not None:
                mesh.triangles.extend(
                    (int(el.get("v1", "")), int(el.get("v2", "")), int(el.get("v3", "")))
                )
            elif tag == "mesh" and mesh is not None and current is not None:
                meshes[current] = mesh
                mesh = None
            elif tag == "component" and current is not None:
                components.setdefault(current, []).append(
                    (el.get("objectid", ""), parse_matrix(el.get("transform")))
                )
            elif tag == "object":
                current = None
            elif tag == "item" and is_printable(el.get("printable")):
                items.append(Item(el.get("objectid", ""), parse_matrix(el.get("transform"))))
            if tag in ("vertex", "triangle", "component", "item", "mesh", "object"):
                el.clear()
    except (ET.ParseError, ValueError, OverflowError) as exc:
        raise PlateRejectedError(PlateError.MODEL_INVALID) from exc
    model = PlateModel(meshes, components, items)
    for mesh_ in meshes.values():
        count = len(mesh_.vertices) // 3
        if not all(math.isfinite(v) for v in mesh_.vertices) or any(
            t < 0 or t >= count for t in mesh_.triangles
        ):
            raise PlateRejectedError(PlateError.MODEL_INVALID)
    if not items or not any(_parts(model, item.object_id, IDENTITY, 0) for item in items):
        raise PlateRejectedError(PlateError.MODEL_INVALID)
    return model


def _parts(
    model: PlateModel, object_id: str, transform: Matrix, depth: int
) -> list[tuple[Mesh, Matrix]]:
    """Meshes of an object with their transforms, following components."""
    if depth > _MAX_COMPONENT_DEPTH:
        raise PlateRejectedError(PlateError.MODEL_INVALID)
    found: list[tuple[Mesh, Matrix]] = []
    mesh = model.meshes.get(object_id)
    if mesh is not None and mesh.triangles:
        found.append((mesh, transform))
    for child, child_transform in model.components.get(object_id, []):
        found += _parts(model, child, multiply(child_transform, transform), depth + 1)
    return found


def _transform_point(m: Matrix, x: float, y: float, z: float) -> tuple[float, float, float]:
    return (
        x * m[0] + y * m[3] + z * m[6] + m[9],
        x * m[1] + y * m[4] + z * m[7] + m[10],
        x * m[2] + y * m[5] + z * m[8] + m[11],
    )


def item_box(model: PlateModel, item: Item) -> Box:
    """World bounding box of a placed part."""
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    for mesh, transform in _parts(model, item.object_id, item.transform, 0):
        v = mesh.vertices
        for k in range(0, len(v), 3):
            p = _transform_point(transform, v[k], v[k + 1], v[k + 2])
            for axis in range(3):
                lo[axis] = min(lo[axis], p[axis])
                hi[axis] = max(hi[axis], p[axis])
    if lo[0] is math.inf:
        raise PlateRejectedError(PlateError.MODEL_INVALID)
    return Box(lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])


# --- bed and arrangement --------------------------------------------------------------------


def parse_bed_shape(text: str) -> list[tuple[float, float]]:
    """`bed_shape` (`0x0,220x0,220x220,0x220`) as a polygon; at least three points."""
    points: list[tuple[float, float]] = []
    try:
        for raw in text.split(","):
            x, y = raw.strip().split("x")
            px, py = float(x), float(y)
            if not (math.isfinite(px) and math.isfinite(py)):
                raise ValueError(raw)
            points.append((px, py))
    except ValueError as exc:
        raise PlateRejectedError(PlateError.BED_INVALID) from exc
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if len(points) < 3 or max(xs) - min(xs) <= _EPS or max(ys) - min(ys) <= _EPS:
        raise PlateRejectedError(PlateError.BED_INVALID)
    area = sum(
        points[k][0] * points[(k + 1) % len(points)][1]
        - points[(k + 1) % len(points)][0] * points[k][1]
        for k in range(len(points))
    )
    if abs(area) / 2 <= _EPS:
        raise PlateRejectedError(PlateError.BED_INVALID)
    return points


def _inside(polygon: Sequence[tuple[float, float]], x: float, y: float) -> bool:
    """Point in polygon (even-odd), points on the edge count as inside."""
    inside = False
    n = len(polygon)
    for k in range(n):
        x1, y1 = polygon[k]
        x2, y2 = polygon[(k + 1) % n]
        cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
        if (
            abs(cross) <= _EPS * max(1.0, abs(x2 - x1) + abs(y2 - y1))
            and min(x1, x2) - _EPS <= x <= max(x1, x2) + _EPS
            and min(y1, y2) - _EPS <= y <= max(y1, y2) + _EPS
        ):
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _rect_on_bed(polygon: Sequence[tuple[float, float]], box: Box) -> bool:
    """The whole footprint is on the bed, also for concave beds (independent review).

    Corners inside, no bed vertex strictly inside the footprint, no bed edge crossing it.
    """
    corners = [
        (box.min_x, box.min_y),
        (box.max_x, box.min_y),
        (box.max_x, box.max_y),
        (box.min_x, box.max_y),
    ]
    if not all(_inside(polygon, x, y) for x, y in corners):
        return False
    # The bed boundary must not enter the footprint's interior anywhere (a notch reaching in
    # along the footprint's edges or through its corners included).
    n = len(polygon)
    return all(not _enters_interior(polygon[k], polygon[(k + 1) % n], box) for k in range(n))


def _enters_interior(a: tuple[float, float], b: tuple[float, float], box: Box) -> bool:
    """True if part of segment a-b (longer than _EPS) lies strictly inside the box in XY."""
    lo_x, hi_x = box.min_x + _EPS, box.max_x - _EPS
    lo_y, hi_y = box.min_y + _EPS, box.max_y - _EPS
    if lo_x >= hi_x or lo_y >= hi_y:
        return False
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - lo_x), (dx, hi_x - a[0]), (-dy, a[1] - lo_y), (dy, hi_y - a[1])):
        if abs(p) < 1e-12:
            if q <= 0:
                return False  # parallel and outside (or on) this boundary
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 >= t1:
            return False
    return (t1 - t0) * math.hypot(dx, dy) > _EPS


def _number(values: Mapping[str, str], key: str) -> float | None:
    raw = values.get(key, "").split(",")[0].strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def spacing_mm(values: Mapping[str, str]) -> float:
    """Gap between parts: PrusaSlicer's default plus room for the brims on both sides.

    Sequential printing (`complete_objects`) needs at least the extruder clearance. The engine
    still checks clearances when slicing and refuses with its reason (D26).
    """
    gap = DEFAULT_SPACING_MM
    if values.get("brim_type", "outer_only") in ("outer_only", "outer_and_inner"):
        brim = max(0.0, _number(values, "brim_width") or 0.0)
        if brim > 0:
            gap += 2 * (brim + max(0.0, _number(values, "brim_separation") or 0.0))
    if values.get("complete_objects", "0").strip() == "1":
        gap = max(gap, _number(values, "extruder_clearance_radius") or 0.0)
    return gap


def arrange(
    boxes: Sequence[Box], bed: Sequence[tuple[float, float]], spacing: float, max_height: float
) -> list[tuple[float, float, float]]:
    """Translations (dx, dy, dz) that place each box on the bed; parts are never rotated.

    One part is centred on the bed. Several parts go in rows (tallest footprint first), the
    block centred on the bed. Every part rests on the bed (min z = 0). Deterministic.
    """
    if not boxes:
        raise PlateRejectedError(PlateError.MODEL_INVALID)
    bx = [p[0] for p in bed]
    by = [p[1] for p in bed]
    bed_box = Box(min(bx), min(by), 0.0, max(bx), max(by), 0.0)
    cx, cy = (bed_box.min_x + bed_box.max_x) / 2, (bed_box.min_y + bed_box.max_y) / 2
    for box in boxes:
        if max_height > 0 and box.height > max_height + _EPS:
            raise PlateRejectedError(PlateError.MODEL_TOO_TALL)
        if box.width > bed_box.width + _EPS or box.depth > bed_box.depth + _EPS:
            raise PlateRejectedError(PlateError.MODEL_TOO_LARGE)
    # Row layout in a local frame starting at (0, 0).
    order = sorted(range(len(boxes)), key=lambda k: (-boxes[k].depth, -boxes[k].width, k))
    origins: dict[int, tuple[float, float]] = {}
    x = y = row_depth = 0.0
    used_width = 0.0
    for k in order:
        box = boxes[k]
        if x > 0 and x + box.width > bed_box.width + _EPS:
            y += row_depth + spacing
            x = row_depth = 0.0
        origins[k] = (x, y)
        used_width = max(used_width, x + box.width)
        x += box.width + spacing
        row_depth = max(row_depth, box.depth)
    used_depth = y + row_depth
    if used_depth > bed_box.depth + _EPS:
        raise PlateRejectedError(PlateError.PLATE_FULL)
    start_x, start_y = cx - used_width / 2, cy - used_depth / 2
    moves: list[tuple[float, float, float]] = []
    for k, box in enumerate(boxes):
        ox, oy = origins[k]
        moves.append((start_x + ox - box.min_x, start_y + oy - box.min_y, -box.min_z))
    placed = [
        Box(b.min_x + dx, b.min_y + dy, 0.0, b.max_x + dx, b.max_y + dy, b.height)
        for b, (dx, dy, _) in zip(boxes, moves, strict=True)
    ]
    if not all(_rect_on_bed(bed, b) for b in placed):
        # Non-rectangular beds (round, L-shaped): the block may leave the polygon.
        raise PlateRejectedError(
            PlateError.MODEL_TOO_LARGE if len(boxes) == 1 else PlateError.PLATE_FULL
        )
    return moves


def arrange_model(model: PlateModel, settings: Mapping[str, str]) -> PlateModel:
    """The model with every printable item moved to its place on the bed (D27)."""
    bed = parse_bed_shape(settings.get("bed_shape", ""))
    boxes = [item_box(model, item) for item in model.items]
    max_height = max(0.0, _number(settings, "max_print_height") or 0.0)
    moves = arrange(boxes, bed, spacing_mm(settings), max_height)
    items = [
        Item(item.object_id, translated(item.transform, *move))
        for item, move in zip(model.items, moves, strict=True)
    ]
    return PlateModel(model.meshes, model.components, items)


def translated(m: Matrix, dx: float, dy: float, dz: float) -> Matrix:
    return (m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8],
            m[9] + dx, m[10] + dy, m[11] + dz)  # fmt: skip


def _format_matrix(m: Matrix) -> bytes:
    return " ".join(f"{v:.6f}".rstrip("0").rstrip(".") or "0" for v in m).encode("ascii")


def _item_attributes(tag: bytes) -> list[tuple[bytes, bytes, bytes]] | None:
    """(leading whitespace, name, quoted raw value) of an `<item ...>` tag; None if unreadable."""
    body = tag[len(b"<item") :]
    end = len(body) - (2 if body.endswith(b"/>") else 1)
    found: list[tuple[bytes, bytes, bytes]] = []
    pos = 0
    while pos < end:
        match = _ATTRIBUTE.match(body, pos)
        if match is None:
            return None if body[pos:end].strip() else found
        found.append((match.group(1), match.group(2), match.group(3)))
        pos = match.end()
    return found


def _attribute_value(raw_quoted: bytes) -> str:
    """The value as an XML parser reads it (entities and character references decoded)."""
    return html.unescape(raw_quoted[1:-1].decode("utf-8", errors="replace"))


def _item_tag_spans(xml: bytes) -> list[tuple[int, int]]:
    """Byte spans of the start tags of core-namespace `<item>` elements, as `parse_model` reads
    them: found by a real XML parser, so text in comments, CDATA or attribute values is never
    taken for a tag (S9, D55). A document type declaration is refused. Raises ValueError.
    """
    parser = expat.ParserCreate(namespace_separator=" ")
    spans: list[tuple[int, int]] = []

    def start(name: str, _: object) -> None:
        if name != _CORE_ITEM:
            return
        match = _START_TAG.match(xml, parser.CurrentByteIndex)
        if match is None:
            raise ValueError("unreadable item tag")
        spans.append(match.span())

    def doctype(*_: object) -> None:
        raise ValueError("document type declarations are not accepted")

    parser.StartElementHandler = start
    parser.StartDoctypeDeclHandler = doctype
    try:
        parser.Parse(xml, True)
    except expat.ExpatError as exc:
        raise ValueError("model part is not well-formed XML") from exc
    return spans


def with_transforms(xml: bytes, transforms: Sequence[Matrix]) -> bytes:
    """The model part with the printable `<item>` transforms replaced, in document order.

    Only the item tags change (the mesh data is left byte for byte). Non-printable items keep
    their transform, as `parse_model` skips them.
    """
    replacements = iter(transforms)
    used = 0

    def replace(tag: bytes) -> bytes:
        nonlocal used
        attributes = _item_attributes(tag)
        if attributes is None:
            raise ValueError("unreadable item tag")
        values = {name: _attribute_value(raw) for _, name, raw in attributes}
        if not is_printable(values.get(b"printable")):
            return tag
        try:
            matrix = next(replacements)
        except StopIteration as exc:
            raise ValueError("fewer transforms than items") from exc
        used += 1
        quoted = b'"' + _format_matrix(matrix) + b'"'
        rebuilt = []
        replaced = False
        for space, name, raw in attributes:
            if name == b"transform" and not replaced:
                raw, replaced = quoted, True
            rebuilt.append(space + name + b"=" + raw)
        if not replaced:
            rebuilt.append(b" transform=" + quoted)
        closing = b"/>" if tag.endswith(b"/>") else b">"
        return b"<item" + b"".join(rebuilt) + closing

    out = bytearray()
    pos = 0
    for start, end in _item_tag_spans(xml):
        out += xml[pos:start]
        out += replace(xml[start:end])
        pos = end
    out += xml[pos:]
    result = bytes(out)
    if used != len(transforms):
        raise ValueError("more transforms than items")
    return result


# --- viewer mesh ---------------------------------------------------------------------------


def encode_mesh(model: PlateModel) -> bytes:
    """The version 1 mesh format described in the module docstring (one part per item mesh)."""
    parts: list[tuple[Mesh, Matrix]] = []
    for item in model.items:
        parts += _parts(model, item.object_id, item.transform, 0)
    out = bytearray(MESH_MAGIC)
    out += struct.pack("<HI", MESH_VERSION, len(parts))
    for mesh, m in parts:
        v = mesh.vertices
        world = array("f")
        for k in range(0, len(v), 3):
            world.extend(_transform_point(m, v[k], v[k + 1], v[k + 2]))
        triangles = array("I", mesh.triangles)
        if sys.byteorder != "little":  # pragma: no cover - the format is little-endian
            world.byteswap()
            triangles.byteswap()
        out += struct.pack("<II", len(v) // 3, len(mesh.triangles) // 3)
        out += world.tobytes() + triangles.tobytes()
    return bytes(out)
