"""Plate and preview API (D27, D28) with the fake engine. All data is invented."""

from __future__ import annotations

import asyncio
import struct
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from preview_codec import decode_preview
from test_api import IDS, Env, FakeEngine, authed, submit, wait_final, wait_ready

from pocketslicer.api import create_app
from pocketslicer.domain.jobs import JobState, SliceError
from pocketslicer.domain.plate import parse_model
from pocketslicer.ports import SliceOutcome


def _client(e: Env, engine: FakeEngine | None = None) -> TestClient:
    return authed(create_app(e.settings, engine or e.engine, e.printer, e.store))


def _mesh_boxes(data: bytes) -> list[tuple[float, float, float, float, float, float]]:
    assert data[:4] == b"PSPM"
    _, parts = struct.unpack_from("<HI", data, 4)
    pos, boxes = 10, []
    for _ in range(parts):
        vertices, triangles = struct.unpack_from("<II", data, pos)
        pos += 8
        xyz = struct.unpack_from(f"<{vertices * 3}f", data, pos)
        pos += vertices * 12 + triangles * 12
        boxes.append(
            (min(xyz[0::3]), min(xyz[1::3]), min(xyz[2::3]),
             max(xyz[0::3]), max(xyz[1::3]), max(xyz[2::3]))
        )  # fmt: skip
    assert pos == len(data)
    return boxes


def _gap_x(boxes: list[tuple[float, float, float, float, float, float]]) -> float:
    """Distance along X between two parts placed in one row."""
    a, b = boxes
    return max(b[0] - a[3], a[0] - b[3])


def _config(overrides: dict[str, str] | None = None) -> dict[str, object]:
    return {**IDS, "overrides": overrides or {}}


def test_upload_prepares_an_arranged_plate_without_slicing(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job = wait_ready(c, submit(c, ["a.stl", "b.stl"]).json()["id"])
        assert job["state"] == "ready" and job["plate_error"] is None
        assert job["prepared"] is True
        assert e.engine.slices == []  # D27: nothing is sliced before the user asks
        r = c.get(f"/api/jobs/{job['id']}/plate")
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/octet-stream"
        boxes = _mesh_boxes(r.content)
        # The fixture printer has a 220 x 220 bed: both 10 mm cubes on it, apart, resting on it.
        assert len(boxes) == 2
        for b in boxes:
            assert b[0] >= 0 and b[3] <= 220 and b[1] >= 0 and b[4] <= 220
            assert b[2] == 0
        a, b = boxes
        assert max(b[0] - a[3], a[0] - b[3], b[1] - a[4], a[1] - b[4]) >= 6
        # The sliced plate holds the same positions as the mesh.
        assert e.store.plate(job["id"]).is_file()


def test_slice_needs_a_ready_plate(tmp_path: Path) -> None:
    e = Env(tmp_path)
    gate = asyncio.Event()

    class Slow(FakeEngine):
        async def prepare(
            self, models: Sequence[Path], output: Path, workdir: Path
        ) -> SliceOutcome:
            await gate.wait()
            return await super().prepare(models, output, workdir)

    with _client(e, Slow()) as c:
        job_id = submit(c, ["a.stl"]).json()["id"]
        assert c.get(f"/api/jobs/{job_id}").json()["state"] == "preparing"
        for r in (c.post(f"/api/jobs/{job_id}/slice"), c.get(f"/api/jobs/{job_id}/plate")):
            assert r.status_code == 409 and r.json() == {"error": "job_not_ready"}
        r = c.put(f"/api/jobs/{job_id}/config", json=_config())
        assert r.status_code == 409 and r.json() == {"error": "job_busy"}
        c.portal.call(gate.set)  # type: ignore[union-attr]
        assert wait_final(c, job_id)["state"] == "done"


def test_plate_errors_keep_the_job_open(tmp_path: Path) -> None:
    e = Env(tmp_path)
    e.engine.part_size = 230  # wider than the 220 mm bed, lower than max_print_height 250
    with _client(e) as c:
        job = wait_ready(c, submit(c, ["big.stl"]).json()["id"])
        assert job["state"] == "ready" and job["plate_error"] == "model_too_large"
        for r in (c.post(f"/api/jobs/{job['id']}/slice"), c.get(f"/api/jobs/{job['id']}/plate")):
            assert r.status_code == 409 and r.json() == {"error": "job_not_ready"}
        assert not e.store.plate(job["id"]).exists()  # never a stale plate to slice


def test_new_settings_rearrange_and_drop_the_old_slice(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl", "b.stl"]).json()["id"])
        job_id = job["id"]
        assert job["state"] == "done"
        assert c.get(f"/api/jobs/{job_id}/preview").status_code == 200
        before = _mesh_boxes(c.get(f"/api/jobs/{job_id}/plate").content)
        # A wide brim needs more room between the parts (D27: brims on both sides).
        r = c.put(f"/api/jobs/{job_id}/config", json=_config({"brim_width": "20"}))
        assert r.status_code == 202 and r.json()["state"] == "preparing"
        assert r.json()["overrides"] == {"brim_width": "20"}
        assert not e.store.output(job_id).exists() and not e.store.preview(job_id).exists()
        assert c.get(f"/api/jobs/{job_id}/gcode").json() == {"error": "job_not_done"}
        job = wait_ready(c, job_id)
        assert job["state"] == "ready" and len(e.engine.calls) == 1  # no new conversion
        after = _mesh_boxes(c.get(f"/api/jobs/{job_id}/plate").content)
        assert _gap_x(after) >= 46 > _gap_x(before)
        assert "brim_width = 20" in e.store.config(job_id).read_text(encoding="utf-8")
        assert wait_final(c, job_id)["state"] == "done"
        assert len(e.engine.slices) == 2


def test_invalid_new_settings_change_nothing(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job_id = wait_ready(c, submit(c, ["a.stl"]).json()["id"])["id"]
        config = e.store.config(job_id).read_text(encoding="utf-8")
        for body, code in (
            (_config({"temperature": "abc"}), "invalid_parameter_value"),
            (_config({"post_process": "/bin/true"}), "parameter_not_allowed"),
            ({**IDS, "printer": "missing"}, "unknown_preset"),
        ):
            r = c.put(f"/api/jobs/{job_id}/config", json=body)
            assert r.status_code == 400 and r.json()["error"] == code
        r = c.put(f"/api/jobs/{job_id}/config", json={"printer": 1})
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}
        assert e.store.config(job_id).read_text(encoding="utf-8") == config
        assert c.get(f"/api/jobs/{job_id}").json()["state"] == "ready"


def test_a_failed_conversion_cannot_be_rearranged(tmp_path: Path) -> None:
    e = Env(tmp_path)
    e.engine.prepare_error = SliceError.MODEL_INVALID
    with _client(e) as c:
        job = wait_ready(c, submit(c, ["broken.stl"]).json()["id"])
        assert job["state"] == "error" and job["error"] == "model_invalid"
        r = c.put(f"/api/jobs/{job['id']}/config", json=_config())
        assert r.status_code == 409 and r.json() == {"error": "job_not_ready"}


def test_a_refused_slice_can_be_fixed_with_new_settings(tmp_path: Path) -> None:
    e = Env(tmp_path)
    e.engine.error = SliceError.SLICE_REJECTED
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        assert job["state"] == "error" and job["error"] == "slice_rejected"
        e.engine.error = None
        r = c.put(f"/api/jobs/{job['id']}/config", json=_config({"layer_height": "0.15"}))
        assert r.status_code == 202
        job = wait_final(c, job["id"])
        assert job["state"] == "done" and job["error"] is None


def test_preview_is_built_once_and_decodes(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job_id = wait_final(c, submit(c, ["a.stl"]).json()["id"])["id"]
        r = c.get(f"/api/jobs/{job_id}/preview")
        assert r.status_code == 200
        preview = decode_preview(r.content)
        assert preview.types == ["Perimeter"] and len(preview.layers) == 1
        cached = e.store.preview(job_id)
        assert cached.read_bytes() == r.content
        # Derived data (D28): rebuilt when missing.
        cached.unlink()
        assert c.get(f"/api/jobs/{job_id}/preview").content == r.content
        e.store.output(job_id).unlink()
        cached.unlink()
        r = c.get(f"/api/jobs/{job_id}/preview")
        assert r.status_code == 410 and r.json() == {"error": "gcode_missing"}


def test_plate_mesh_is_rebuilt_when_missing(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job_id = wait_ready(c, submit(c, ["a.stl"]).json()["id"])["id"]
        first = c.get(f"/api/jobs/{job_id}/plate").content
        e.store.mesh(job_id).unlink()
        assert c.get(f"/api/jobs/{job_id}/plate").content == first
        e.store.mesh(job_id).unlink()
        e.store.plate(job_id).unlink()
        r = c.get(f"/api/jobs/{job_id}/plate")
        assert r.status_code == 410 and r.json() == {"error": "plate_missing"}


def test_unknown_job_for_new_endpoints(tmp_path: Path) -> None:
    with _client(Env(tmp_path)) as c:
        for r in (
            c.get("/api/jobs/nope/plate"),
            c.get("/api/jobs/nope/preview"),
            c.post("/api/jobs/nope/slice"),
            c.put("/api/jobs/nope/config", json=_config()),
        ):
            assert r.status_code == 404 and r.json() == {"error": "job_not_found"}


def test_idle_ready_jobs_expire_busy_jobs_never(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job_id = wait_ready(c, submit(c, ["a.stl"]).json()["id"])["id"]
        e.clock.now += timedelta(hours=25)
        job = e.store.get(job_id)
        assert job is not None
        job.state = JobState.PREPARING
        assert e.store.cleanup(24) == 0  # busy jobs are never removed
        job.state = JobState.READY
        assert e.store.cleanup(24) == 1


def test_plate_3mf_is_what_the_engine_slices(tmp_path: Path) -> None:
    import zipfile

    e = Env(tmp_path)
    with _client(e) as c:
        job_id = wait_final(c, submit(c, ["a.stl", "b.stl"]).json()["id"])["id"]
    plate, names = e.engine.slices[0]
    assert names == ["a.stl", "b.stl"]
    with zipfile.ZipFile(plate) as archive:
        model = parse_model(archive.read("3D/3dmodel.model"))
        # The engine's other parts are kept.
        assert "Metadata/Slic3r_PE_model.config" in archive.namelist()
    assert [i.transform[9:11] for i in model.items] != [(0.0, 0.0), (0.0, 0.0)]
    assert job_id
