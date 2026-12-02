"""Regression tests for the independent review of the P2 backend (2026-11-30, B1-B11)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from test_api import PASSWORD, STL, USERNAME, Env, FakeEngine, authed, form, submit, wait_final

from pocketslicer.adapters.moonraker import Moonraker
from pocketslicer.api import create_app
from pocketslicer.config import load_settings
from pocketslicer.ports import SliceOutcome


def _client(e: Env) -> TestClient:
    return authed(create_app(e.settings, e.engine, e.printer, e.store))


# B1 + B3: a write error is a JSON 507, leaves no orphan job, and never logs the file name.
def test_write_error_is_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    e = Env(tmp_path)
    real_open = Path.open

    def failing_open(self: Path, mode: str = "r", *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if "models" in self.parts and "w" in mode:
            raise OSError(28, "No space left on device", str(self))
        return real_open(self, mode, *args, **kwargs)  # type: ignore[call-overload]

    with _client(e) as c:
        monkeypatch.setattr(Path, "open", failing_open)
        with caplog.at_level(logging.INFO):
            r = submit(c, ["SecretPersonName.stl"])
        monkeypatch.undo()
        assert r.status_code == 507 and r.json() == {"error": "storage_error"}
        assert not any((e.settings.data_dir / "jobs").iterdir())
        assert e.engine.calls == []
        assert "SecretPersonName" not in caplog.text


# B2: every error response has the {"error": code} shape.
@pytest.mark.parametrize(
    ("method", "path", "kwargs", "status", "code"),
    [
        ("post", "/api/jobs", {"data": form()}, 400, "invalid_request"),
        ("post", "/api/jobs", {"files": [("files", ("a.stl", STL))]}, 400, "invalid_request"),
        ("get", "/api/nothing", {}, 404, "not_found"),
        ("delete", "/api/jobs/x", {}, 404, "not_found"),
    ],
)
def test_error_shape(
    tmp_path: Path, method: str, path: str, kwargs: dict[str, object], status: int, code: str
) -> None:
    with _client(Env(tmp_path)) as c:
        r = getattr(c, method)(path, **kwargs)
        assert r.status_code == status and r.json() == {"error": code}


def test_send_with_invalid_body(tmp_path: Path) -> None:
    with _client(Env(tmp_path)) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        r = c.post(
            f"/api/jobs/{job['id']}/send",
            content=b"not json",
            headers={"content-type": "application/json"},
        )
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}


def test_unhandled_exception_is_json_and_logs_type_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    e = Env(tmp_path)

    class Boom(FakeEngine):
        async def slice(
            self,
            profile: Path,
            plate: Path,
            output: Path,
            workdir: Path,
            model_names: Sequence[str] = (),
        ) -> SliceOutcome:
            raise RuntimeError("secret detail /data/jobs/SecretPersonName.stl")

    with authed(create_app(e.settings, Boom(), e.printer, e.store)) as c:
        with caplog.at_level(logging.INFO):
            job = wait_final(c, submit(c, ["SecretPersonName.stl"]).json()["id"])
        assert job["state"] == "error" and job["error"] == "engine_failed"
        assert "SecretPersonName" not in caplog.text and "secret detail" not in caplog.text


# B4: an unwritable data folder does not stop the app; jobs are refused with a code.
def test_unwritable_data_dir(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a folder", encoding="utf-8")
    e = Env(tmp_path, {"DATA_DIR": str(blocker)})
    with _client(e) as c:
        assert c.get("/api/health").status_code == 200
        assert "data_dir_unwritable" in c.get("/api/config").json()["warnings"]
        r = submit(c, ["a.stl"])
        assert r.status_code == 503 and r.json() == {"error": "data_dir_unwritable"}


def test_empty_dirs_fall_back_to_defaults() -> None:
    s = load_settings({"DATA_DIR": " ", "PROFILES_DIR": ""})
    assert s.data_dir == Path("/data") and s.profiles_dir == Path("/profiles")


# B5: an oversized request is refused before the body is read.
def test_oversized_request_refused_early(tmp_path: Path) -> None:
    with _client(Env(tmp_path)) as c:
        r = c.post(
            "/api/jobs",
            content=b"x",
            headers={
                "content-type": "multipart/form-data; boundary=x",
                "content-length": str(50 * 1024 * 1024),
            },
        )
        assert r.status_code == 413 and r.json() == {"error": "upload_too_large"}


# B6 + B7: bad API keys become warnings, never crashes.
def test_api_key_file_not_utf8(tmp_path: Path) -> None:
    key = tmp_path / "key"
    key.write_bytes(b"\xff\xfe\x00bad")
    s = load_settings({"MOONRAKER_API_KEY_FILE": str(key)})
    assert s.moonraker_api_key is None and "moonraker_api_key_file_unreadable" in s.warnings


@pytest.mark.parametrize("value", ["clé", "two words", "line\nbreak"])
def test_api_key_invalid_characters(value: str) -> None:
    s = load_settings({"MOONRAKER_API_KEY": value})
    assert s.moonraker_api_key is None and "moonraker_api_key_invalid" in s.warnings


# B8: a success body that is not a JSON object is still a success.
async def test_moonraker_non_object_body(tmp_path: Path) -> None:
    gcode = tmp_path / "o.gcode"
    gcode.write_bytes(b"G1 X1\n")
    printer = Moonraker(
        "http://p.example.lan",
        transport=httpx.MockTransport(lambda r: httpx.Response(201, json=["unexpected"])),
    )
    outcome = await printer.upload(gcode, "o.gcode", start_print=True)
    assert outcome.ok and not outcome.print_started


# B9: a G-code that disappeared is a 410 with a code.
def test_missing_gcode(tmp_path: Path) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        e.store.output(job["id"]).unlink()
        for r in (
            c.get(f"/api/jobs/{job['id']}/gcode"),
            c.post(f"/api/jobs/{job['id']}/send", json={"print": False}),
        ):
            assert r.status_code == 410 and r.json() == {"error": "gcode_missing"}


# B11: the queue is bounded.
def test_queue_limit(tmp_path: Path) -> None:
    e = Env(tmp_path, {"MAX_QUEUED_JOBS": "2"})
    gate = asyncio.Event()

    class Slow(FakeEngine):
        async def prepare(
            self, models: Sequence[Path], output: Path, workdir: Path
        ) -> SliceOutcome:
            await gate.wait()
            return await super().prepare(models, output, workdir)

    with authed(create_app(e.settings, Slow(), e.printer, e.store)) as c:
        assert submit(c, ["a.stl"]).status_code == 202
        assert submit(c, ["b.stl"]).status_code == 202
        r = submit(c, ["c.stl"])
        assert r.status_code == 429 and r.json() == {"error": "queue_full"}
        c.portal.call(gate.set)  # type: ignore[union-attr]


# Final review M1: the queue limit holds when uploads overlap.
async def test_queue_limit_concurrent(tmp_path: Path) -> None:
    e = Env(tmp_path, {"MAX_QUEUED_JOBS": "2", "MAX_UPLOAD_MB": "50"})
    gate = asyncio.Event()

    class Slow(FakeEngine):
        async def prepare(
            self, models: Sequence[Path], output: Path, workdir: Path
        ) -> SliceOutcome:
            await gate.wait()
            return await super().prepare(models, output, workdir)

    app = create_app(e.settings, Slow(), e.printer, e.store)
    big = b"solid x\n" + b"x" * (4 * 1024 * 1024)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            login = {"username": USERNAME, "password": PASSWORD}
            assert (await client.post("/api/session", json=login)).status_code == 200

            async def one(i: int) -> int:
                files = {"files": (f"m{i}.stl", big, "application/octet-stream")}
                r = await client.post("/api/jobs", data=form(), files=files)
                return r.status_code

            codes = await asyncio.gather(*(one(i) for i in range(8)))
        gate.set()
    assert codes.count(202) == 2 and codes.count(429) == 6, codes


# Final review L2: only a real JSON true starts a print.
@pytest.mark.parametrize("value", ["yes", "1", 1, "true"])
def test_print_flag_is_strict(tmp_path: Path, value: object) -> None:
    e = Env(tmp_path)
    with _client(e) as c:
        job = wait_final(c, submit(c, ["a.stl"]).json()["id"])
        r = c.post(f"/api/jobs/{job['id']}/send", json={"print": value})
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}
        assert e.printer.uploads == []


# Final review: the engine process is killed when slicing is cancelled (shutdown).
async def test_engine_killed_on_cancel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from pocketslicer.adapters.prusaslicer_cli import PrusaSlicerCli

    monkeypatch.setenv("FAKE_MODE", "hang")
    fake = [sys.executable, str(Path(__file__).with_name("fake_prusaslicer.py"))]
    engine = PrusaSlicerCli(fake, timeout_s=60)
    model = tmp_path / "m.stl"
    model.write_bytes(STL)
    seen: list[asyncio.subprocess.Process] = []
    real_exec = asyncio.create_subprocess_exec

    async def spy(*args: str, **kwargs: object) -> asyncio.subprocess.Process:
        proc = await real_exec(*args, **kwargs)  # type: ignore[arg-type]
        seen.append(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    task = asyncio.create_task(
        engine.slice(tmp_path / "p.ini", model, tmp_path / "o.gcode", tmp_path)
    )
    for _ in range(100):
        if seen:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.wait_for(seen[0].wait(), 10)
    assert seen[0].returncode is not None
