"""Test-only decoder of the binary G-code preview (D28); formats.ts in the frontend mirrors it."""

from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass
class DecodedPath:
    type_name: str
    width_mm: float
    points: list[tuple[float, float]]


@dataclass
class DecodedLayer:
    z: float
    height: float
    paths: list[DecodedPath]


@dataclass
class DecodedPreview:
    version: int
    step: float
    bounds: tuple[float, float, float, float]
    types: list[str]
    layers: list[DecodedLayer]


def decode_preview(data: bytes) -> DecodedPreview:
    if data[:4] != b"PSGP":
        raise ValueError("bad magic")
    pos = 4
    version, ox, oy, step, *box = struct.unpack_from("<H7f", data, pos)
    pos += struct.calcsize("<H7f")
    (type_count,) = struct.unpack_from("<B", data, pos)
    pos += 1
    types = []
    for _ in range(type_count):
        length = data[pos]
        types.append(data[pos + 1 : pos + 1 + length].decode("ascii"))
        pos += 1 + length
    (layer_count,) = struct.unpack_from("<I", data, pos)
    pos += 4
    layers = []
    for _ in range(layer_count):
        z, height, path_count = struct.unpack_from("<ffI", data, pos)
        pos += 12
        paths = []
        for _ in range(path_count):
            type_index, width_um, count = struct.unpack_from("<BHI", data, pos)
            pos += 7
            raw = struct.unpack_from(f"<{count * 2}H", data, pos)
            pos += count * 4
            points = [(ox + raw[k] * step, oy + raw[k + 1] * step) for k in range(0, len(raw), 2)]
            paths.append(DecodedPath(types[type_index], width_um / 1000, points))
        layers.append(DecodedLayer(z, height, paths))
    if pos != len(data):
        raise ValueError("trailing bytes")
    return DecodedPreview(version, step, (box[0], box[1], box[2], box[3]), types, layers)
