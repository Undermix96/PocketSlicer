"""Verifier tests: JS viewer decoders (formats.js) against the Python encoders."""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
from array import array
from pathlib import Path
from typing import Any

import pytest
from preview_codec import decode_preview

from pocketslicer.domain.gcode_preview import (
    GcodePreview,
    PreviewLayer,
    PreviewPath,
    encode_preview,
)

ROOT = Path(__file__).resolve().parent.parent
FORMATS = (ROOT / "frontend" / "viewer" / "formats.js").as_uri()
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node missing")

SCRIPT = f"""
import {{ decodePreview, decodeMesh }} from "{FORMATS}";
const chunks = []; for await (const c of process.stdin) chunks.push(c);
const buf = Buffer.concat(chunks);
const mode = process.argv[1];
const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length);
try {{
  if (mode === "preview") {{
    const p = decodePreview(ab);
    const layers = [];
    for (let l = 0; l < p.layerZ.length; l++) {{
      const paths = [];
      for (let i = p.layerPathStart[l]; i < p.layerPathStart[l+1]; i++) {{
        paths.push({{ type: p.types[p.pathType[i]], width: p.pathWidth[i],
          xy: Array.from(p.xy.subarray(p.pathStart[i]*2, p.pathStart[i+1]*2)) }});
      }}
      layers.push({{ z: p.layerZ[l], h: p.layerHeight[l], paths }});
    }}
    console.log(JSON.stringify({{ ok: true, types: p.types, bounds: p.bounds, layers }}));
  }} else {{
    const m = decodeMesh(ab);
    const parts = m.map(x => [Array.from(x.positions), Array.from(x.indices)]);
    console.log(JSON.stringify({{ ok: true, parts }}));
  }}
}} catch (e) {{ console.log(JSON.stringify({{ ok: false, error: String(e && e.message || e) }})); }}
"""


def run(mode: str, data: bytes) -> dict[str, Any]:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", SCRIPT, mode],
        input=data,
        capture_output=True,
        timeout=20,
        check=True,
    )
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def mk(layers_spec: Any, types: Any = ("A", "B")) -> GcodePreview:
    layers = []
    for z, paths in layers_spec:
        layer = PreviewLayer(z, 0.2)
        for ti, w, pts in paths:
            layer.paths.append(PreviewPath(ti, w, array("f", [c for p in pts for c in p])))
        layers.append(layer)
    return GcodePreview(list(types), layers)


def compare(preview: GcodePreview) -> dict[str, Any]:
    data = encode_preview(preview)
    js = run("preview", data)
    assert js["ok"], js
    py = decode_preview(data)
    assert js["types"] == py.types
    assert len(js["layers"]) == len(py.layers)
    for jl, pl in zip(js["layers"], py.layers, strict=True):
        assert jl["z"] == pytest.approx(pl.z, abs=1e-6)
        assert len(jl["paths"]) == len(pl.paths)
        for jp, pp in zip(jl["paths"], pl.paths, strict=True):
            assert jp["type"] == pp.type_name
            assert jp["width"] == pytest.approx(pp.width_mm, abs=1e-4)
            flat = [c for pt in pp.points for c in pt]
            assert jp["xy"] == pytest.approx(flat, abs=1e-3)
    return js


def test_empty_preview() -> None:
    js = compare(GcodePreview([], []))
    assert js["layers"] == []


def test_zero_path_layers_and_empty_paths() -> None:
    compare(mk([(0.2, []), (0.6, [(1, 0.45, [(1, 1), (2, 2)])])]))


def test_many_types() -> None:
    types = [f"T{i}" for i in range(255)]
    compare(mk([(0.2, [(254, 0.4, [(0, 0), (10, 10)])])], types=types))


def test_wide_plate_step_above_001() -> None:
    # span 1000 mm -> step > 0.01
    js = compare(mk([(0.2, [(0, 0.4, [(0, 0), (1000, 1000), (500.123, 3.3)])])]))
    assert js["bounds"][2] == pytest.approx(1000, abs=0.01)


def test_negative_and_offset_origin() -> None:
    compare(mk([(0.2, [(0, 0.4, [(-50.5, -20.25), (300.75, 250.5)])])]))


def test_mesh_matches_python() -> None:
    verts = array("f", [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1])
    tris = array("I", [0, 1, 2, 0, 1, 3])
    out = bytearray(b"PSPM" + struct.pack("<HI", 1, 2))
    for _ in range(2):
        out += struct.pack("<II", 4, 2) + verts.tobytes() + tris.tobytes()
    js = run("mesh", bytes(out))
    assert js["ok"] and len(js["parts"]) == 2
    assert js["parts"][0][0] == list(verts) and js["parts"][1][1] == list(tris)


def test_mesh_zero_parts_and_empty_part() -> None:
    assert run("mesh", b"PSPM" + struct.pack("<HI", 1, 0))["parts"] == []
    data = b"PSPM" + struct.pack("<HI", 1, 1) + struct.pack("<II", 0, 0)
    assert run("mesh", data)["parts"] == [[[], []]]


@pytest.mark.parametrize("mode", ["preview", "mesh"])
def test_garbage_and_truncated_throw_not_hang(mode: str) -> None:
    import random

    rnd = random.Random(1)  # noqa: S311
    good = (
        encode_preview(mk([(0.2, [(0, 0.4, [(0, 0), (5, 5), (9, 1)])]), (0.4, [])]))
        if mode == "preview"
        else b"PSPM"
        + struct.pack("<HI", 1, 1)
        + struct.pack("<II", 3, 1)
        + array("f", [0] * 9).tobytes()
        + array("I", [0, 1, 2]).tobytes()
    )
    assert run(mode, good)["ok"]
    for cut in range(0, len(good)):
        assert run(mode, good[:cut])["ok"] is False, cut
    assert run(mode, good + b"\0")["ok"] is False
    for _ in range(40):
        junk = bytearray(good)
        junk[rnd.randrange(len(junk))] = rnd.randrange(256)
        run(mode, bytes(junk))  # must terminate (no hang / crash); result may be ok
    assert run(mode, b"")["ok"] is False
    assert run(mode, b"XXXX" + good[4:])["ok"] is False
    # huge counts
    huge = bytearray(good)
    huge[-8:-4] = b"\xff\xff\xff\xff"
    run(mode, bytes(huge))


def test_preview_path_type_index_out_of_range_is_rejected() -> None:
    # Untrusted data: a type index >= typeCount would render with an undefined colour.
    data = bytearray(encode_preview(mk([(0.2, [(0, 0.4, [(0, 0), (5, 5)])])])))
    # locate path header: after types + layer header
    types_len = sum(1 + len(t) for t in ["A", "B"])
    pos = 34 + 1 + types_len + 4 + 12
    data[pos] = 200
    assert run("preview", bytes(data))["ok"] is False


def test_mesh_index_out_of_range_is_rejected() -> None:
    verts = array("f", [0, 0, 0, 1, 0, 0, 0, 1, 0])
    data = (
        b"PSPM"
        + struct.pack("<HI", 1, 1)
        + struct.pack("<II", 3, 1)
        + verts.tobytes()
        + array("I", [0, 1, 99]).tobytes()
    )
    assert run("mesh", data)["ok"] is False


def test_app_js_does_not_call_methods_on_viewers_false() -> None:
    # `viewers` is null (not loaded) or false (no WebGL / no module support). `false?.x()` throws
    # "is not a function": after one job without WebGL, a new upload or a settings change dies
    # silently before polling (repro with a browser without WebGL: PUT /config then no poll).
    # Fixed by keeping `viewers` null when unavailable; both guarantees are checked.
    source = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "viewers = false" not in source, "an unavailable viewer module must stay null"
    assert "viewers?." not in source, "optional chaining does not guard against `false`"
