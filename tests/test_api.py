"""REST API with a fake engine and a fake printer (no network, no PrusaSlicer)."""

from __future__ import annotations

import io
import json
import shutil
import time
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pocketslicer.api import create_app
from pocketslicer.config import load_settings
from pocketslicer.domain.jobs import SliceError
from pocketslicer.domain.presets import PresetType, preset_id
from pocketslicer.ports import SendError, SliceOutcome, UploadOutcome
from pocketslicer.store import JobStore

FIXTURES = Path(__file__).resolve().parent.parent / "engine" / "test" / "fixtures"
BUNDLE = "bundle-invented.ini"
NAMES = {
    PresetType.PRINTER: "Invented Printer 220",
    PresetType.FILAMENT: "Invented PLA",
    PresetType.PRINT: "Invented 0.20mm",
}
IDS = {t.value: preset_id(BUNDLE, t, n) for t, n in NAMES.items()}
STL = b"solid invented\nendsolid invented\n"
GCODE = (
    "G28\nM83\n;LAYER_CHANGE\n;Z:0.2\n;TYPE:Perimeter\nG1 X1 Y1\nG1 X20 Y1 E1\n"
    "; filament used [mm] = 100.0\n; filament used [g] = 0.3\n"
    "; estimated printing time (normal mode) = 2m 3s\n"
)
NS3MF = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
# Invented credentials of the single test user (D52).
USERNAME = "invented-user"
PASSWORD = "invented-password-1234"


def authed(app: FastAPI) -> TestClient:
    """A client logged in as the single user (D52); cookies stay with the client."""
    c = TestClient(app)
    response = c.post("/api/session", json={"username": USERNAME, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return c


def fake_3mf(count: int, size: float = 10.0) -> bytes:
    """An invented engine 3MF: one cube per model, all at the origin (as the engine exports)."""
    s = size
    corners = [(x, y, z) for z in (0, s) for y in (0, s) for x in (0, s)]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]  # fmt: skip
    mesh = (
        "<mesh><vertices>"
        + "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in corners)
        + "</vertices><triangles>"
        + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
        + "</triangles></mesh>"
    )
    objects = "".join(f'<object id="{k + 1}" type="model">{mesh}</object>' for k in range(count))
    items = "".join(
        f'<item objectid="{k + 1}" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>'
        for k in range(count)
    )
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="{NS3MF}">'
        f"<resources>{objects}</resources><build>{items}</build></model>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("3D/3dmodel.model", xml)
        archive.writestr("Metadata/Slic3r_PE_model.config", "<config/>")
    return buffer.getvalue()


class FakeEngine:
    def __init__(self) -> None:
        self.error: SliceError | None = None  # of the slice
        self.prepare_error: SliceError | None = None
        self.calls: list[list[Path]] = []  # models of each prepare
        self.slices: list[tuple[Path, list[str]]] = []  # plate and model names of each slice
        self.part_size = 10.0

    async def prepare(self, models: Sequence[Path], output: Path, workdir: Path) -> SliceOutcome:
        assert all(m.exists() for m in models)
        self.calls.append(list(models))
        if self.prepare_error is None:
            output.write_bytes(fake_3mf(len(models), self.part_size))
        return SliceOutcome(error=self.prepare_error, exit_code=0, seconds=0.0)

    async def slice(
        self,
        profile: Path,
        plate: Path,
        output: Path,
        workdir: Path,
        model_names: Sequence[str] = (),
    ) -> SliceOutcome:
        assert profile.exists() and plate.exists()
        self.slices.append((plate, list(model_names)))
        if self.error is None:
            output.write_bytes(GCODE.encode())
        return SliceOutcome(error=self.error, exit_code=0, seconds=0.0)


class FakePrinter:
    def __init__(self) -> None:
        self.error: SendError | None = None
        self.uploads: list[tuple[str, bool, bytes]] = []

    async def upload(self, gcode: Path, remote_name: str, start_print: bool) -> UploadOutcome:
        self.uploads.append((remote_name, start_print, gcode.read_bytes()))
        return UploadOutcome(error=self.error, print_started=start_print and self.error is None)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Env:
    def __init__(self, tmp_path: Path, env: dict[str, str] | None = None) -> None:
        self.profiles = tmp_path / "profiles"
        self.profiles.mkdir()
        shutil.copy(FIXTURES / BUNDLE, self.profiles / BUNDLE)
        (self.profiles / "notes.txt").write_text("not a profile", encoding="utf-8")
        base = {
            "MOONRAKER_URL": "http://printer.example.lan:7125",
            "PROFILES_DIR": str(self.profiles),
            "DATA_DIR": str(tmp_path / "data"),
            "MAX_UPLOAD_MB": "1",
            "MAX_FILES": "3",
            "AUTH_USERNAME": USERNAME,
            "AUTH_PASSWORD": PASSWORD,
        }
        base.update(env or {})
        self.settings = load_settings(base)
        self.engine = FakeEngine()
        self.printer = FakePrinter()
        self.clock = Clock()
        self.store = JobStore(self.settings.data_dir, self.clock)


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


@pytest.fixture
def client(env: Env) -> Iterator[TestClient]:
    app = create_app(env.settings, env.engine, env.printer, env.store)
    with authed(app) as c:
        yield c


def form(
    overrides: Mapping[str, object] | None = None, ids: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Form fields of a job: preset ids (the fixture's by default) and overrides."""
    fields = {**IDS, **(ids or {})}
    if overrides is not None:
        fields["overrides"] = json.dumps(overrides)
    return fields


def submit(
    client: TestClient,
    names: list[str],
    data: bytes = STL,
    overrides: Mapping[str, object] | None = None,
    ids: Mapping[str, str] | None = None,
) -> Any:
    files = [("files", (n, data, "application/octet-stream")) for n in names]
    return client.post("/api/jobs", data=form(overrides, ids), files=files)


def wait_state(client: TestClient, job_id: str, states: tuple[str, ...]) -> dict[str, Any]:
    for _ in range(500):
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in states:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job did not reach {states}")


def wait_ready(client: TestClient, job_id: str) -> dict[str, Any]:
    """Waits for the plate (D27): ready, or error if the models could not be converted."""
    return wait_state(client, job_id, ("ready", "error"))


def wait_final(client: TestClient, job_id: str) -> dict[str, Any]:
    """The whole flow: waits for the plate, starts the slice, waits for the end."""
    job = wait_ready(client, job_id)
    if job["state"] == "ready" and job["plate_error"] is None:
        r = client.post(f"/api/jobs/{job_id}/slice")
        assert r.status_code == 202, r.text
    return wait_state(client, job_id, ("done", "error")) if job["state"] == "ready" else job


def test_api_answers_are_never_cached(client: TestClient) -> None:
    for path in ("/api/health", "/api/config", "/api/profiles", "/api/jobs/nope"):
        assert client.get(path).headers["cache-control"] == "no-store", path


def test_health_and_config(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    cfg = client.get("/api/config").json()
    assert cfg["printer_configured"] is True
    assert cfg["retention_hours"] == 24 and cfg["warnings"] == []
    assert "key" not in str(cfg).lower()


def test_config_never_exposes_api_key(tmp_path: Path) -> None:
    e = Env(tmp_path, {"MOONRAKER_API_KEY": "invented-secret-value"})
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        for path in ("/api/config", "/api/profiles", "/api/health"):
            assert "invented-secret-value" not in c.get(path).text


def test_profiles_lists_presets_by_type(client: TestClient) -> None:
    assert client.get("/api/profiles").json() == {
        t.value: [{"id": IDS[t.value], "name": n}] for t, n in NAMES.items()
    }


def test_happy_path_two_models(client: TestClient, env: Env) -> None:
    r = submit(client, ["cube.stl", "Pyramid.3MF"])
    assert r.status_code == 202
    job = wait_final(client, r.json()["id"])
    assert job["state"] == "done" and job["error"] is None
    assert job["models"] == ["cube.stl", "Pyramid.3mf"]
    assert job["stats"]["print_time_s"] == 123
    assert job["stats"]["filament_g"] == pytest.approx(0.3)
    assert len(env.engine.calls[0]) == 2
    plate, names = env.engine.slices[0]
    assert plate == env.store.plate(job["id"]) and names == ["cube.stl", "Pyramid.3mf"]

    g = client.get(f"/api/jobs/{job['id']}/gcode")
    assert g.status_code == 200 and g.text == GCODE
    assert job["gcode_name"] in g.headers["content-disposition"]

    for start in (False, True):
        s = client.post(f"/api/jobs/{job['id']}/send", json={"print": start})
        assert s.status_code == 200 and s.json() == {"ok": True, "print_started": start}
    assert [(n, p) for n, p, _ in env.printer.uploads] == [
        (job["gcode_name"], False),
        (job["gcode_name"], True),
    ]
    assert env.printer.uploads[0][2] == GCODE.encode()


@pytest.mark.parametrize(
    ("names", "ids", "status", "code"),
    [
        ([], {}, 400, "invalid_request"),
        (["a.stl"], {"printer": "missing"}, 400, "unknown_preset"),
        (["a.stl"], {"printer": IDS["filament"]}, 400, "unknown_preset"),  # wrong type
        (["a.stl"], {"print": "../bundle-invented.ini"}, 400, "unknown_preset"),
        (["a.obj"], {}, 400, "unsupported_file_type"),
        (["a.stl", "b.stl", "c.stl", "d.stl"], {}, 400, "too_many_files"),
    ],
)
def test_job_validation(
    client: TestClient, names: list[str], ids: dict[str, str], status: int, code: str | None
) -> None:
    r = submit(client, names, ids=ids)
    assert r.status_code == status
    if code:
        assert r.json() == {"error": code}


def test_upload_too_large_leaves_nothing(client: TestClient, env: Env) -> None:
    r = submit(client, ["big.stl"], data=b"x" * (1024 * 1024 + 1))
    assert r.status_code == 413 and r.json() == {"error": "upload_too_large"}
    jobs_dir = env.settings.data_dir / "jobs"
    assert not any(jobs_dir.iterdir())
    assert env.engine.calls == []


def test_slice_error_is_reported(client: TestClient, env: Env) -> None:
    env.engine.prepare_error = SliceError.MODEL_INVALID
    job = wait_final(client, submit(client, ["broken.stl"]).json()["id"])
    assert job["state"] == "error" and job["error"] == "model_invalid" and job["stats"] is None
    assert client.get(f"/api/jobs/{job['id']}/gcode").json() == {"error": "job_not_done"}
    r = client.post(f"/api/jobs/{job['id']}/send", json={"print": False})
    assert r.status_code == 409 and r.json() == {"error": "job_not_done"}


@pytest.mark.parametrize("error", list(SendError))
def test_send_errors(client: TestClient, env: Env, error: SendError) -> None:
    job = wait_final(client, submit(client, ["a.stl"]).json()["id"])
    env.printer.error = error
    r = client.post(f"/api/jobs/{job['id']}/send", json={"print": True})
    assert r.status_code == 502 and r.json() == {"error": error.value}


def test_printer_not_configured(tmp_path: Path) -> None:
    e = Env(tmp_path, {"MOONRAKER_URL": ""})
    with authed(create_app(e.settings, e.engine, None, e.store)) as c:
        cfg = c.get("/api/config").json()
        assert cfg["printer_configured"] is False
        assert "moonraker_url_missing" in cfg["warnings"]
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        assert job["state"] == "done"
        r = c.post(f"/api/jobs/{job['id']}/send", json={"print": False})
        assert r.status_code == 503 and r.json() == {"error": "printer_not_configured"}


def test_unknown_job(client: TestClient) -> None:
    for path in ("/api/jobs/nope", "/api/jobs/nope/gcode"):
        assert client.get(path).json() == {"error": "job_not_found"}


def test_profiles_dir_missing(tmp_path: Path) -> None:
    e = Env(tmp_path, {"PROFILES_DIR": str(tmp_path / "absent")})
    with authed(create_app(e.settings, e.engine, e.printer, e.store)) as c:
        assert c.get("/api/profiles").status_code == 503
        assert "profiles_dir_unreadable" in c.get("/api/config").json()["warnings"]


def test_retention_cleanup(client: TestClient, env: Env) -> None:
    job_id = wait_final(client, submit(client, ["a.stl"]).json()["id"])["id"]
    folder = env.store.folder(job_id)
    assert folder.exists()
    env.clock.now += timedelta(hours=23)
    assert env.store.cleanup(env.settings.retention_hours) == 0
    env.clock.now += timedelta(hours=2)
    assert env.store.cleanup(env.settings.retention_hours) == 1
    assert not folder.exists()
    assert client.get(f"/api/jobs/{job_id}").status_code == 404


def test_retention_zero_keeps_everything(env: Env) -> None:
    job = env.store.create({}, {}, ["a.stl"], "")
    job.fail(SliceError.NO_OUTPUT, env.clock.now)
    env.clock.now += timedelta(days=365)
    assert env.store.cleanup(0) == 0 and env.store.get(job.id) is not None
    assert env.store.folder(job.id).exists()


def test_leftover_folders_removed_at_start(tmp_path: Path) -> None:
    e = Env(tmp_path)
    stale = e.settings.data_dir / "jobs" / "old"
    stale.mkdir(parents=True)
    with authed(create_app(e.settings, e.engine, e.printer, e.store)):
        assert not stale.exists()


def test_refusal_reason_is_in_the_job_view(client: TestClient, env: Env) -> None:
    class Refusing(FakeEngine):
        async def slice(
            self,
            profile: Path,
            plate: Path,
            output: Path,
            workdir: Path,
            model_names: Sequence[str] = (),
        ) -> SliceOutcome:
            return SliceOutcome(
                error=SliceError.SLICE_REJECTED, exit_code=0, seconds=0.0, detail="Too tall."
            )

    e = env
    with authed(create_app(e.settings, Refusing(), e.printer, e.store)) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
    assert job["error"] == "slice_rejected" and job["error_detail"] == "Too tall."
    ok = wait_final(client, submit(client, ["b.stl"]).json()["id"])
    assert ok["error_detail"] is None
