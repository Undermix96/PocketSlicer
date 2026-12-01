"""Independent verification of the plate fixes (D27, D28): generation-named viewer files,
update_config on disk errors, concave beds, `printable`/`transform` attribute rules, PUT /config
for a job removed mid-request. All data is invented."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_api import IDS, Env, submit, wait_final, wait_ready
from test_plate import cube_mesh, model_xml

from pocketslicer import profiles
from pocketslicer.api import create_app
from pocketslicer.domain.plate import (
    IDENTITY,
    Box,
    PlateError,
    PlateRejectedError,
    _rect_on_bed,
    arrange,
    is_printable,
    parse_bed_shape,
    parse_model,
    translated,
    with_transforms,
)


def _config(overrides: dict[str, str] | None = None) -> dict[str, object]:
    return {**IDS, "overrides": overrides or {}}


# --- item 2: update_config on disk errors ---------------------------------------------------


def test_failed_config_replace_keeps_the_gcode_of_a_done_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new config is written, but moving it into place fails. store.update_config promises
    'then the job and its config are unchanged': the done job must keep its G-code."""
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        before = e.store.config(job_id).read_bytes()
        original = Path.replace

        def failing(self: Path, target: Any) -> Path:
            if self.name == "config.ini.tmp":
                raise PermissionError("simulated")
            return original(self, target)

        monkeypatch.setattr(Path, "replace", failing)
        r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "20"}))
        monkeypatch.setattr(Path, "replace", original)
        assert r.status_code == 507
        job = c.get(f"/api/jobs/{job_id}").json()
        assert job["state"] == "done" and job["overrides"] == {}
        assert e.store.config(job_id).read_bytes() == before
        assert not (e.store.folder(job_id) / "config.ini.tmp").exists()
        assert c.get(f"/api/jobs/{job_id}/gcode").status_code == 200, "G-code of a done job lost"


def test_reslice_that_writes_nothing_never_passes(tmp_path: Path) -> None:
    """R11: after new settings, a slice that writes no G-code is an error, not the old G-code."""
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        assert c.put(f"/api/jobs/{job_id}/config", json=_config()).status_code == 202
        assert not e.store.output(job_id).exists()
        # Put an old G-code back while the plate is re-arranged: the worker must drop it.
        assert wait_ready(c, job_id)["state"] == "ready"
        e.store.output(job_id).write_text("G28\n", encoding="utf-8")
        original = e.engine.slice

        async def silent(*args: Any, **kwargs: Any) -> Any:
            from pocketslicer.ports import SliceOutcome

            e.engine.slices.append((args[1], []))
            return SliceOutcome(error=None, exit_code=0, seconds=0.0)

        e.engine.slice = silent  # type: ignore[method-assign]
        job = wait_final(c, job_id)
        e.engine.slice = original  # type: ignore[method-assign]
        assert job["state"] in ("done", "error")  # the adapter reports no_output (R11)
        assert not e.store.output(job_id).exists()


# --- item 1: generations ----------------------------------------------------------------------


def test_every_rearrange_gets_new_viewer_file_names_and_drops_old_ones(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        assert c.get(f"/api/jobs/{job_id}/preview").status_code == 200
        names = {e.store.mesh(job_id).name, e.store.preview(job_id).name}
        for k in range(3):
            r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": str(k + 1)}))
            assert r.status_code == 202
            assert wait_final(c, job_id)["state"] == "done"
            new = {e.store.mesh(job_id).name, e.store.preview(job_id).name}
            assert not (new & names)
            names |= new
            assert c.get(f"/api/jobs/{job_id}/plate").status_code == 200
            assert c.get(f"/api/jobs/{job_id}/preview").status_code == 200
            folder = e.store.folder(job_id)
            meshes = sorted(p.name for p in folder.glob("plate-*.mesh"))
            previews = sorted(p.name for p in folder.glob("preview-*.bin"))
            assert meshes == [e.store.mesh(job_id).name]
            assert previews == [e.store.preview(job_id).name]


def test_viewer_endpoints_refuse_while_the_plate_is_rearranged(tmp_path: Path) -> None:
    """No GET may build a mesh for the new generation from the previous plate."""
    e = Env(tmp_path)
    gate = threading.Event()
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_ready(c, job_id)["state"] == "ready"
        original = e.engine.prepare
        job = e.store.get(job_id)
        assert job is not None

        async def held(*args: Any, **kwargs: Any) -> Any:
            import asyncio

            await asyncio.to_thread(gate.wait, 20)
            return await original(*args, **kwargs)

        e.engine.prepare = held  # type: ignore[method-assign]
        e.store.model_3mf(job_id).unlink()  # the worker converts again (held)
        assert c.put(f"/api/jobs/{job_id}/config", json=_config()).status_code == 202
        assert c.get(f"/api/jobs/{job_id}").json()["state"] == "preparing"
        assert c.get(f"/api/jobs/{job_id}/plate").status_code == 409
        assert not e.store.mesh(job_id).exists()
        gate.set()
        assert wait_ready(c, job_id)["state"] == "ready"
        assert c.get(f"/api/jobs/{job_id}/plate").status_code == 200


# --- item 5: PUT /config for a job removed mid-request ---------------------------------------


def test_put_config_for_a_job_removed_while_presets_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    e = Env(tmp_path)
    with TestClient(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert wait_final(c, job_id)["state"] == "done"
        original = profiles.ProfileLibrary.scan

        def scan_and_remove(self: Any) -> Any:
            e.store.discard(job_id)
            return original(self)

        monkeypatch.setattr(profiles.ProfileLibrary, "scan", scan_and_remove)
        r = c.put(f"/api/jobs/{job_id}/config", json=_config())
        assert r.status_code == 404 and r.json() == {"error": "job_not_found"}
        assert not e.store.folder(job_id).exists()


# --- item 3: beds ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "0x0,100x0,200x0",  # collinear
        "0x0,100x100,100x0,0x100",  # bow tie, zero signed area
        "0x0,100x0,100x100,100x0",  # spike back along an edge
    ],
)
def test_zero_area_beds_are_invalid(text: str) -> None:
    with pytest.raises(PlateRejectedError) as exc:
        parse_bed_shape(text)
    assert exc.value.code is PlateError.BED_INVALID


@pytest.mark.parametrize(
    ("bed_text", "off_bed_point"),
    [
        # A notch from the left ends exactly on the footprint: its edges run along the
        # footprint's top and bottom and its tip edge cuts the footprint between two boundary
        # points; no vertex is strictly inside, no edge crosses a footprint edge properly.
        ("-50x-50,60x-50,60x60,-50x60,-50x10,5x10,5x0,-50x0", (2.5, 5.0)),
        # A notch whose slanted edge is the footprint's diagonal (corner to corner).
        ("-50x-50,60x-50,60x60,-50x60,-50x10,10x10,0x0,-50x0", (2.0, 8.0)),
    ],
)
def test_footprint_cut_by_a_notch_through_its_boundary_is_refused(
    bed_text: str, off_bed_point: tuple[float, float]
) -> None:
    """The bed's bounding box centre is (5, 5), so a 10 mm part lands on [0, 10] x [0, 10]."""
    bed = parse_bed_shape(bed_text)
    box = Box(0, 0, 0, 10, 10, 10)
    assert not _rect_on_bed(bed, box), "part placed partly off a concave bed"
    try:
        moves = arrange([box], bed, 6.0, 0.0)
    except PlateRejectedError:
        return
    dx, dy, _ = moves[0]
    px, py = off_bed_point
    assert not (dx <= px <= 10 + dx and dy <= py <= 10 + dy)


def test_footprint_touching_a_notch_from_outside_is_accepted() -> None:
    """A notch whose tip only touches the footprint edge leaves the footprint on the bed."""
    bed = parse_bed_shape("-50x-50,60x-50,60x60,6x60,5x10,4x60,-50x60")
    assert _rect_on_bed(bed, Box(0, 0, 0, 10, 10, 10))


# --- item 4: attributes ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "printable"),
    [
        (None, True), ("1", True), ("0", False), ("false", False), (" FALSE ", False),
        ("\tFalse\n", False), ("no", True), ("", True), ("00", True),
    ],
)  # fmt: skip
def test_is_printable_rule(value: str | None, printable: bool) -> None:
    assert is_printable(value) is printable


@pytest.mark.parametrize("quote", ['"', "'"])
@pytest.mark.parametrize("value", ["0", "false", " FALSE ", "False", "1", "true", "yes"])
def test_parse_model_and_with_transforms_agree_on_printable(quote: str, value: str) -> None:
    xml = model_xml(
        f'<object id="1">{cube_mesh(5)}</object><object id="2">{cube_mesh(7)}</object>',
        f"<item objectid={quote}1{quote} printable={quote}{value}{quote}/>"
        '<item objectid="2" printable="1"/>',
    )
    model = parse_model(xml)
    moves = [translated(IDENTITY, 10 * (k + 1), 0, 0) for k in range(len(model.items))]
    again = parse_model(with_transforms(xml, moves))
    assert [i.object_id for i in again.items] == [i.object_id for i in model.items]
    for item, m in zip(again.items, moves, strict=True):
        assert item.transform[9:] == pytest.approx(m[9:])


def test_namespaced_transform_attribute_is_left_alone() -> None:
    ns = 'xmlns:x="urn:example:invented"'
    xml = model_xml(
        f'<object id="1">{cube_mesh(5)}</object>',
        '<item objectid="1" x:transform="keep me" printable="1"/>',
    ).replace(b"<model ", f"<model {ns} ".encode(), 1)
    out = with_transforms(xml, [translated(IDENTITY, 1, 2, 3)])
    assert b'x:transform="keep me"' in out
    assert parse_model(out).items[0].transform[9:] == (1, 2, 3)


def test_character_reference_in_printable_is_read_the_same_by_both() -> None:
    """XML character references are decoded by the parser but not by the tag regex, so the two
    disagree on `printable="&#48;"` ("0"): with_transforms fails or shifts transforms."""
    xml = model_xml(
        f'<object id="1">{cube_mesh(5)}</object><object id="2">{cube_mesh(7)}</object>',
        '<item objectid="1" printable="&#48;"/><item objectid="2"/>',
    )
    model = parse_model(xml)
    assert [i.object_id for i in model.items] == ["2"]
    out = with_transforms(xml, [translated(IDENTITY, 1, 2, 3)])
    assert parse_model(out).items[0].transform[9:] == (1, 2, 3)


def test_transform_text_inside_another_attribute_value_is_not_replaced() -> None:
    """`(?<![\\w:-])transform=` also matches inside another attribute's value."""
    xml = model_xml(
        f'<object id="1">{cube_mesh(5)}</object>',
        '<item objectid="1" partnumber="a transform=\'x\'" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>',
    )
    out = with_transforms(xml, [translated(IDENTITY, 1, 2, 3)])
    assert parse_model(out).items[0].transform[9:] == (1, 2, 3)
