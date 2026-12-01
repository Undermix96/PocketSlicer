"""Independent verification of the two-step job flow (D27, D28): races, stale files, arrangement
invariants, 3MF robustness, and the real engine on an offset bed. All data is invented."""

from __future__ import annotations

import io
import itertools
import math
import random
import re
import threading
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_api import IDS, Env, FakeEngine, submit, wait_final, wait_ready, wait_state
from test_api_plate import _mesh_boxes
from test_prusaslicer_adapter import FIXTURES, REAL, _model_part

from pocketslicer import plates
from pocketslicer.adapters.prusaslicer_cli import PrusaSlicerCli
from pocketslicer.api import create_app
from pocketslicer.domain.gcode_preview import encode_preview, parse_preview
from pocketslicer.domain.plate import (
    Box,
    PlateRejectedError,
    arrange,
    arrange_model,
    encode_mesh,
    item_box,
    parse_bed_shape,
    parse_model,
)
from pocketslicer.plates import build_plate
from pocketslicer.ports import SliceOutcome

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
OTHER_GCODE = (
    "G28\nM83\n;LAYER_CHANGE\n;Z:0.2\n;TYPE:External perimeter\nG1 X50 Y50\nG1 X90 Y50 E2\n"
    "G1 X90 Y90 E2\n; filament used [mm] = 50.0\n; filament used [g] = 0.1\n"
    "; estimated printing time (normal mode) = 1m 3s\n"
)


class TwoGcodes(FakeEngine):
    """Writes a different G-code on every second slice, so a stale preview is detectable."""

    async def slice(
        self,
        profile: Path,
        plate: Path,
        output: Path,
        workdir: Path,
        model_names: Sequence[str] = (),
    ) -> SliceOutcome:
        outcome = await super().slice(profile, plate, output, workdir, model_names)
        if len(self.slices) % 2 == 0:
            output.write_text(OTHER_GCODE, encoding="utf-8")
        return outcome


def _gate_first_write(monkeypatch: pytest.MonkeyPatch, name: str) -> tuple[Any, Any]:
    """Blocks the first cached-file write of `name` until released (simulates a slow build)."""
    original = plates._atomic_write
    entered, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    pending = [True]

    def gated(path: Path, data: bytes) -> None:
        with lock:
            block = pending[0] and path.name == name
            if block:
                pending[0] = False
        if block:
            entered.set()
            assert release.wait(20)
        original(path, data)

    monkeypatch.setattr(plates, "_atomic_write", gated)
    return entered, release


def _config(overrides: dict[str, str]) -> dict[str, object]:
    return {**IDS, "overrides": overrides}


# --- races between the viewer endpoints and a settings change ----------------------------------


def test_preview_built_during_a_settings_change_is_not_served_for_the_new_slice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET /preview parses the old G-code; meanwhile PUT /config drops it and a new slice runs.
    The preview served for the new slice must describe the new G-code, not the old one."""
    e = Env(tmp_path)
    engine = TwoGcodes()
    entered, release = _gate_first_write(monkeypatch, "preview-0.bin")  # generation 0
    with TestClient(create_app(e.settings, engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl", "b.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        result: dict[str, Any] = {}
        t = threading.Thread(target=lambda: result.update(r=c.get(f"/api/jobs/{job_id}/preview")))
        t.start()
        assert entered.wait(20)
        r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "5"}))
        assert r.status_code == 202, r.text
        release.set()
        t.join(20)
        assert wait_final(c, job_id)["state"] == "done"
        gcode = e.store.output(job_id).read_text(encoding="utf-8")
        assert gcode == OTHER_GCODE  # the second slice
        served = c.get(f"/api/jobs/{job_id}/preview").content
        expected = encode_preview(parse_preview(io.StringIO(OTHER_GCODE)))
        assert served == expected, "stale preview of the previous G-code served"


def test_mesh_rebuilt_during_a_rearrange_is_not_served_for_the_new_plate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET /plate rebuilds a missing mesh from the old plate; meanwhile PUT /config re-arranges.
    The mesh served afterwards must be the one of the current plate.3mf."""
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl", "b.stl"]).json()["id"]
        assert wait_ready(c, job_id)["state"] == "ready"
        e.store.mesh(job_id).unlink()
        entered, release = _gate_first_write(monkeypatch, "plate-0.mesh")  # generation 0
        result: dict[str, Any] = {}
        t = threading.Thread(target=lambda: result.update(r=c.get(f"/api/jobs/{job_id}/plate")))
        t.start()
        assert entered.wait(20)
        r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "20"}))
        assert r.status_code == 202, r.text
        assert wait_ready(c, job_id)["state"] == "ready"
        release.set()
        t.join(20)
        served = c.get(f"/api/jobs/{job_id}/plate").content
        current = encode_mesh(parse_model(_model_part(e.store.plate(job_id))))
        assert served == current, "stale mesh of the previous plate served"


def test_failed_config_write_changes_nothing(tmp_path: Path) -> None:
    """store.update_config documents 'Raises OSError; then nothing changed'. A disk error while
    dropping the old slice must not leave the new config on disk under the old job settings,
    nor delete the G-code of a job that stays `done`."""
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        config_before = e.store.config(job_id).read_bytes()
        # A disk error while writing the new config (cached viewer files are named by
        # generation and never served again, so they cannot make the change fail).
        (e.store.folder(job_id) / "config.ini.tmp").mkdir()
        r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "20"}))
        assert r.status_code == 507 and r.json() == {"error": "storage_error"}
        job = c.get(f"/api/jobs/{job_id}").json()
        assert job["state"] == "done" and job["overrides"] == {}
        assert e.store.config(job_id).read_bytes() == config_before, "config.ini was rewritten"
        assert c.get(f"/api/jobs/{job_id}/gcode").status_code == 200, "G-code of a done job lost"


def test_state_machine_rejects_double_actions(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_ready(c, job_id)["state"] == "ready"
        first = c.post(f"/api/jobs/{job_id}/slice")
        second = c.post(f"/api/jobs/{job_id}/slice")
        assert first.status_code == 202
        # Either the second sees a busy job, or the first already finished.
        assert second.status_code == 409 or c.get(f"/api/jobs/{job_id}").json()["state"] == "done"
        assert wait_state(c, job_id, ("done", "error"))["state"] == "done"
        assert len(e.engine.slices) == 1 + (second.status_code == 202)
        # A done job cannot be sliced again without new settings.
        assert c.post(f"/api/jobs/{job_id}/slice").json() == {"error": "job_not_ready"}


# --- arrangement invariants ---------------------------------------------------------------------


def test_concave_bed_keeps_the_whole_footprint_on_the_bed() -> None:
    """A U-shaped bed (notch from the top middle): all four corners of a wide part are on the
    arms, but its middle covers the notch. The part must be refused, not placed off the bed."""
    bed = parse_bed_shape("0x0,220x0,220x220,140x220,140x100,80x100,80x220,0x220")
    box = Box(0, 0, 0, 200, 150, 10)
    try:
        moves = arrange([box], bed, 6.0, 0.0)
    except PlateRejectedError:
        return
    dx, dy, _ = moves[0]
    # The notch point (110, 160) lies inside the placed footprint but not on the bed.
    assert not (box.min_x + dx <= 110 <= box.max_x + dx and box.min_y + dy <= 160 <= box.max_y + dy)


@pytest.mark.parametrize(
    "bed_text",
    [
        "0x0,220x0,220x220,0x220",
        "-20x-30,180x-30,180x170,-20x170",  # offset origin
        "-125x-125,125x-125,125x125,-125x125",  # centred origin
        "100x50,400x50,400x150,100x150",  # wide and shallow, far from 0
    ],
)
def test_random_layouts_respect_every_invariant(bed_text: str) -> None:
    bed = parse_bed_shape(bed_text)
    xs, ys = [p[0] for p in bed], [p[1] for p in bed]
    rng = random.Random(8)  # noqa: S311 - reproducible test data
    for _ in range(300):
        boxes = []
        for _ in range(rng.randint(1, 9)):
            x0, y0, z0 = rng.uniform(-300, 300), rng.uniform(-300, 300), rng.uniform(-50, 50)
            boxes.append(
                Box(x0, y0, z0, x0 + rng.uniform(0.5, 90), y0 + rng.uniform(0.5, 90),
                    z0 + rng.uniform(0.5, 60))
            )  # fmt: skip
        spacing = rng.choice([0.0, 6.0, 17.5, 45.0])
        try:
            moves = arrange(boxes, bed, spacing, 0.0)
        except PlateRejectedError:
            continue
        assert moves == arrange(boxes, bed, spacing, 0.0)  # deterministic
        placed = [
            (b.min_x + dx, b.min_y + dy, b.min_z + dz, b.max_x + dx, b.max_y + dy)
            for b, (dx, dy, dz) in zip(boxes, moves, strict=True)
        ]
        for p in placed:
            assert p[2] == pytest.approx(0, abs=1e-9)  # resting on the bed
            assert p[0] >= min(xs) - 1e-6 and p[3] <= max(xs) + 1e-6
            assert p[1] >= min(ys) - 1e-6 and p[4] <= max(ys) + 1e-6
        if len(boxes) == 1:
            cx = (placed[0][0] + placed[0][3]) / 2
            cy = (placed[0][1] + placed[0][4]) / 2
            assert cx == pytest.approx((min(xs) + max(xs)) / 2)
            assert cy == pytest.approx((min(ys) + max(ys)) / 2)
        for a, b in itertools.combinations(placed, 2):
            gap = max(b[0] - a[3], a[0] - b[3], b[1] - a[4], a[1] - b[4])
            assert gap >= spacing - 1e-6


def test_arrange_model_changes_only_the_translation_of_rotated_items() -> None:
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    mesh = (
        "<mesh><vertices>"
        + "".join(
            f'<vertex x="{x}" y="{y}" z="{z}"/>' for z in (0, 10) for y in (0, 10) for x in (0, 10)
        )
        + '</vertices><triangles><triangle v1="0" v2="1" v3="2"/>'
        '<triangle v1="4" v2="5" v3="6"/></triangles></mesh>'
    )
    xml = (
        f'<model xmlns="{NS}"><resources><object id="1" type="model">{mesh}</object>'
        f'<object id="2" type="model"><components><component objectid="1" '
        f'transform="1 0 0 0 1 0 0 0 1 -5 -5 3"/></components></object></resources><build>'
        f'<item objectid="2" transform="{c} {s} 0 {-s} {c} 0 0 0 2 -400 77 -30"/>'
        f'<item objectid="1"/></build></model>'
    ).encode()
    model = parse_model(xml)
    settings = {"bed_shape": "-20x-30,180x-30,180x170,-20x170", "max_print_height": "250"}
    arranged = arrange_model(model, settings)
    for before, after in zip(model.items, arranged.items, strict=True):
        assert after.transform[:9] == before.transform[:9]
        box = item_box(arranged, after)
        assert box.min_z == pytest.approx(0, abs=1e-6)
        assert box.min_x >= -20 - 1e-6 and box.max_x <= 180 + 1e-6
        assert box.min_y >= -30 - 1e-6 and box.max_y <= 170 + 1e-6


# --- 3MF robustness -----------------------------------------------------------------------------


def _zip_3mf(xml: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("3D/3dmodel.model", xml)
    return buffer.getvalue()


def test_non_printable_item_with_single_quotes_does_not_crash_the_plate(tmp_path: Path) -> None:
    """parse_model skips any item whose printable attribute is "0"; with_transforms only skips
    the literal bytes printable="0". The two must agree, or build_plate raises ValueError (the
    worker then reports engine_failed instead of a plate)."""
    cube = (
        '<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="10" y="0" z="0"/>'
        '<vertex x="0" y="10" z="0"/><vertex x="0" y="0" z="10"/></vertices><triangles>'
        '<triangle v1="0" v2="1" v3="2"/><triangle v1="0" v2="1" v3="3"/></triangles></mesh>'
    )
    xml = (
        f'<model xmlns="{NS}"><resources><object id="1" type="model">{cube}</object></resources>'
        "<build><item objectid='1' printable='0'/><item objectid=\"1\"/></build></model>"
    ).encode()
    model = tmp_path / "model.3mf"
    model.write_bytes(_zip_3mf(xml))
    settings = {"bed_shape": "0x0,220x0,220x220,0x220"}
    try:
        result = build_plate(model, tmp_path / "plate.3mf", tmp_path / "plate.mesh", settings)
    except ValueError as exc:
        pytest.fail(f"build_plate raised {type(exc).__name__}: {exc}")
    assert result is None


def test_mesh_format_round_trip_matches_the_plate_boxes(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl", "b.stl", "c.stl"]).json()["id"]
        assert wait_ready(c, job_id)["state"] == "ready"
        boxes = _mesh_boxes(c.get(f"/api/jobs/{job_id}/plate").content)
        placed = parse_model(_model_part(e.store.plate(job_id)))
        expected = [item_box(placed, i) for i in placed.items]
        assert len(boxes) == len(expected) == 3
        for got, want in zip(boxes, expected, strict=True):
            assert got == pytest.approx(
                (want.min_x, want.min_y, want.min_z, want.max_x, want.max_y, want.max_z),
                abs=1e-3,
            )


def test_plate_logs_hold_no_file_names(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    e = Env(tmp_path)
    e.engine.part_size = 230  # plate error path too
    secret = "Mario-Rossi-secret"  # noqa: S105 - an invented file name
    with (
        caplog.at_level("DEBUG"),
        TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c,
    ):
        job_id = submit(c, [f"{secret}.stl"]).json()["id"]
        assert wait_ready(c, job_id)["plate_error"] == "model_too_large"
        c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "3"}))
        wait_ready(c, job_id)
    assert secret not in caplog.text and "Mario" not in caplog.text


# --- real engine (inside the app image) ---------------------------------------------------------


def _ascii_stl_cube(x0: float, y0: float, z0: float, size: float) -> str:
    v = [
        (x0 + size * x, y0 + size * y, z0 + size * z)
        for z in (0, 1)
        for y in (0, 1)
        for x in (0, 1)
    ]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]  # fmt: skip
    out = ["solid invented"]
    for a, b, cc in faces:
        out.append(" facet normal 0 0 0\n  outer loop")
        out += [f"   vertex {v[k][0]} {v[k][1]} {v[k][2]}" for k in (a, b, cc)]
        out.append("  endloop\n endfacet")
    out.append("endsolid invented")
    return "\n".join(out) + "\n"


def _rotated_cube_3mf(size: float, degrees: float) -> bytes:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    corners = [(size * x, size * y, size * z) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]  # fmt: skip
    mesh = (
        "<mesh><vertices>"
        + "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in corners)
        + "</vertices><triangles>"
        + "".join(f'<triangle v1="{a}" v2="{b}" v3="{d}"/>' for a, b, d in faces)
        + "</triangles></mesh>"
    )
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="{NS}">'
        f'<resources><object id="1" type="model">{mesh}</object></resources><build>'
        f'<item objectid="1" transform="{c:.6f} {s:.6f} 0 {-s:.6f} {c:.6f} 0 0 0 1 300 -80 12"/>'
        "</build></model>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats'
            '.org/package/2006/content-types"><Default Extension="rels" ContentType="application/'
            'vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType'
            '="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.'
            'openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.'
            'model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"'
            "/></Relationships>",
        )
        archive.writestr("3D/3dmodel.model", xml)
    return buffer.getvalue()


@pytest.mark.engine
@pytest.mark.skipif(not REAL, reason="real PrusaSlicer binary not available")
async def test_real_engine_offset_bed_rotated_3mf_and_floating_stl(tmp_path: Path) -> None:
    """Real positions on an offset bed: a floating STL far off the bed and a rotated, raised
    3MF part. The G-code must place each part where the plate put it."""
    stl = tmp_path / "floating-invented.stl"
    stl.write_text(_ascii_stl_cube(-150, 260, 40, 12), encoding="ascii")
    mf = tmp_path / "rotated-invented.3mf"
    mf.write_bytes(_rotated_cube_3mf(20, 30))
    bed = "-20x-30,180x-30,180x170,-20x170"
    ini = tmp_path / "printer-offset-invented.ini"
    text = (FIXTURES / "printer-invented.ini").read_text(encoding="utf-8")
    ini.write_text(re.sub(r"(?m)^bed_shape = .*$", f"bed_shape = {bed}", text), encoding="utf-8")
    engine = PrusaSlicerCli(timeout_s=300)
    model = tmp_path / "model.3mf"
    prepared = await engine.prepare([stl, mf], model, tmp_path)
    assert prepared.ok, (tmp_path / "engine-prepare.log").read_text(encoding="utf-8")
    plate = tmp_path / "plate.3mf"
    settings = {"bed_shape": bed, "max_print_height": "250"}
    assert build_plate(model, plate, tmp_path / "plate.mesh", settings) is None
    out = tmp_path / "out.gcode"
    outcome = await engine.slice(ini, plate, out, tmp_path, [stl.name, mf.name])
    assert outcome.ok, (tmp_path / "engine.log").read_text(encoding="utf-8")
    gcode = out.read_text(encoding="utf-8")
    placed = parse_model(_model_part(plate))
    boxes = [item_box(placed, i) for i in placed.items]
    for b in boxes:
        assert b.min_z == pytest.approx(0, abs=1e-4)
        assert b.min_x >= -20 - 1e-4 and b.max_x <= 180 + 1e-4
        assert b.min_y >= -30 - 1e-4 and b.max_y <= 170 + 1e-4
    expected = sorted(((b.min_x + b.max_x) / 2, (b.min_y + b.max_y) / 2) for b in boxes)
    centres = sorted(
        (float(x), float(y))
        for x, y in re.findall(r"EXCLUDE_OBJECT_DEFINE .*CENTER=([-\d.]+),([-\d.]+)", gcode)
    )
    assert len(centres) == 2
    flat = [v for centre in centres for v in centre]
    assert flat == pytest.approx([v for centre in expected for v in centre], abs=0.05)
    # Both parts start on the first layer (resting on the bed, not floating).
    first_layer = gcode.split(";LAYER_CHANGE", 2)[1]
    assert ";Z:0.2" in first_layer
    assert len(re.findall(r"EXCLUDE_OBJECT_START", first_layer)) == 2
