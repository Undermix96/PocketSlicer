"""End-to-end checks against the running e2e stack (tests/e2e/compose.e2e.yaml).

Runs on the host: `uv run python tests/e2e/run_e2e.py`. Prints PASS/FAIL per check and exits 1 if
any check fails. Uses only invented fixtures (engine/test/fixtures).
"""

from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "engine" / "test" / "fixtures"
COMPOSE = ["docker", "compose", "-f", str(Path(__file__).with_name("compose.e2e.yaml"))]
APP = "http://127.0.0.1:28080"
NOPRINTER = "http://127.0.0.1:28081"
NOAUTH = "http://127.0.0.1:28082"
MOONRAKER = "http://127.0.0.1:27125"
# Invented credentials of the e2e stack (compose.e2e.yaml, D52).
LOGIN = {"username": "invented-e2e-user", "password": "invented-e2e-password-1234"}
_clients: dict[str, httpx.Client] = {}


def http(base: str) -> httpx.Client:
    """A client logged in to one app; one per app, as cookies ignore the port."""
    if base not in _clients:
        client = httpx.Client(timeout=10)
        r = client.post(f"{base}/api/session", json=LOGIN)
        assert r.status_code == 200, r.text
        _clients[base] = client
    return _clients[base]


results: list[tuple[str, bool, str]] = []


def check(name: str) -> Callable[[Callable[[], str | None]], None]:
    def run(fn: Callable[[], str | None]) -> None:
        try:
            detail = fn() or ""
            results.append((name, True, detail))
        except Exception as exc:
            results.append((name, False, f"{type(exc).__name__}: {exc}"))

    return run


SECRETS = (
    "invented-e2e-key",
    "invented-not-a-key",
    "invented-not-a-password",
    "/invented/script.sh",
    LOGIN["password"],
)
# The eight P4 parameters with valid values (docs/ENGINE.md §3.6).
OVERRIDES = {
    "layer_height": "0.15",
    "fill_density": "35%",
    "fill_pattern": "gyroid",
    "perimeters": "4",
    "support_material": "1",
    "brim_width": "5",
    "temperature": "222",
    "bed_temperature": "66",
}


def preset_ids(base: str) -> dict[str, str]:
    """The first preset of each type (the invented bundle has one of each)."""
    listed = http(base).get(f"{base}/api/profiles", timeout=10).json()
    return {t: listed[t][0]["id"] for t in ("printer", "filament", "print")}


def submit(base: str, names: list[str], overrides: dict[str, str] | None = None) -> httpx.Response:
    files = [("files", (n, (FIXTURES / n).read_bytes(), "application/octet-stream")) for n in names]
    data = {**preset_ids(base), "overrides": json.dumps(overrides or {})}
    return http(base).post(f"{base}/api/jobs", data=data, files=files, timeout=60)


def config_block(gcode: str) -> dict[str, str]:
    """The `; key = value` config block at the end of a G-code."""
    block = {}
    for line in gcode.splitlines()[-800:]:
        if line.startswith("; ") and " = " in line:
            key, value = line[2:].split(" = ", 1)
            block[key] = value
    return block


def wait_state(base: str, job_id: str, states: tuple[str, ...]) -> dict[str, Any]:
    for _ in range(600):
        job: dict[str, Any] = http(base).get(f"{base}/api/jobs/{job_id}", timeout=10).json()
        if job["state"] in states:
            return job
        time.sleep(0.5)
    raise AssertionError(f"job did not reach {states}")


def wait_ready(base: str, job_id: str) -> dict[str, Any]:
    """D27: the engine converted the models and the app arranged the plate (or failed)."""
    return wait_state(base, job_id, ("ready", "error"))


def wait(base: str, job_id: str) -> dict[str, Any]:
    """The whole flow: plate ready, then the slice, then the end."""
    job = wait_ready(base, job_id)
    if job["state"] != "ready" or job["plate_error"] is not None:
        return job
    r = http(base).post(f"{base}/api/jobs/{job_id}/slice", timeout=10)
    assert r.status_code == 202, r.text
    return wait_state(base, job_id, ("done", "error"))


def mesh_centres(data: bytes) -> list[tuple[float, float]]:
    """Footprint centres of the parts in a plate mesh (format: domain/plate.py)."""
    assert data[:4] == b"PSPM"
    _, parts = struct.unpack_from("<HI", data, 4)
    pos, centres = 10, []
    for _ in range(parts):
        vertices, triangles = struct.unpack_from("<II", data, pos)
        pos += 8
        xyz = struct.unpack_from(f"<{vertices * 3}f", data, pos)
        pos += vertices * 12 + triangles * 12
        xs, ys = xyz[0::3], xyz[1::3]
        centres.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    return sorted(centres)


def gcode_centres(gcode: str) -> list[tuple[float, float]]:
    found = re.findall(r"EXCLUDE_OBJECT_DEFINE .*CENTER=([-\d.]+),([-\d.]+)", gcode)
    return sorted((float(x), float(y)) for x, y in found)


def _spread(centres: list[tuple[float, float]]) -> float:
    """Distance along X between the first two part centres."""
    return abs(centres[1][0] - centres[0][0])


def invented_box_stl(size: float) -> bytes:
    """An invented ASCII STL cube of the given size (mm)."""
    corners = [(x, y, z) for z in (0, size) for y in (0, size) for x in (0, size)]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]  # fmt: skip
    lines = ["solid invented_box"]
    for a, b, c in faces:
        lines += ["facet normal 0 0 0", "outer loop"]
        lines += [f"vertex {x} {y} {z}" for x, y, z in (corners[a], corners[b], corners[c])]
        lines += ["endloop", "endfacet"]
    lines.append("endsolid invented_box")
    return "\n".join(lines).encode()


def received() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = httpx.get(f"{MOONRAKER}/_received", timeout=10).json()
    return data


def main() -> int:
    state: dict[str, Any] = {}

    @check("health and config, no secret in responses")
    def _() -> str:
        assert http(APP).get(f"{APP}/api/health").json() == {"status": "ok"}
        cfg = http(APP).get(f"{APP}/api/config").json()
        assert cfg["printer_configured"] is True and cfg["warnings"] == [], cfg
        texts = [http(APP).get(f"{APP}{p}").text for p in ("/api/config", "/api/profiles", "/")]
        texts.append(http(APP).get(f"{APP}/api/profiles/values", params=preset_ids(APP)).text)
        for text in texts:
            assert not [s for s in SECRETS if s in text]
        return f"version {cfg['version']}"

    @check("container healthcheck is healthy")
    def _() -> str:
        out = subprocess.run(
            [*COMPOSE, "ps", "--format", "{{.Service}} {{.Health}}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "pocketslicer healthy" in out, out
        return out.strip().replace("\n", "; ")

    @check("presets listed by type from the bundle")
    def _() -> str:
        listed = http(APP).get(f"{APP}/api/profiles").json()
        names = {t: [p["name"] for p in listed[t]] for t in ("printer", "filament", "print")}
        assert names == {
            "printer": ["Invented Printer 220"],
            "filament": ["Invented PLA"],
            "print": ["Invented 0.20mm"],
        }, names
        return "; ".join(f"{t}: {', '.join(n)}" for t, n in names.items())

    @check("the eight P4 overrides reach the G-code (real engine)")
    def _() -> str:
        r = submit(APP, ["cube-20mm-invented.stl"], OVERRIDES)
        assert r.status_code == 202, r.text
        job = wait(APP, r.json()["id"])
        assert job["state"] == "done", job
        assert job["overrides"] == OVERRIDES, job["overrides"]
        gcode = http(APP).get(f"{APP}/api/jobs/{job['id']}/gcode", timeout=30).text
        block = config_block(gcode)
        assert {k: block.get(k) for k in OVERRIDES} == OVERRIDES, block
        assert "M104 S222" in gcode
        return ", ".join(f"{k}={v}" for k, v in OVERRIDES.items())

    @check("engine refusal shows PrusaSlicer's reason (D26)")
    def _() -> str:
        r = submit(APP, ["cube-20mm-invented.stl"], {"layer_height": "0.5"})
        assert r.status_code == 202, r.text
        job = wait(APP, r.json()["id"])
        assert job["state"] == "error" and job["error"] == "slice_rejected", job
        assert job["error_detail"] == "Layer height can't be greater than nozzle diameter", job
        logs = subprocess.run(
            [*COMPOSE, "logs", "--no-color", "pocketslicer"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "slice failed: error=slice_rejected" in logs, logs[-2000:]
        assert "cube-20mm-invented" not in logs and "/data/jobs" not in logs
        return str(job["error_detail"])

    @check("invalid and unsafe overrides are refused with the parameter")
    def _() -> str:
        cases = [
            ({"temperature": "abc"}, "invalid_parameter_value"),
            ({"fill_pattern": "nope"}, "invalid_parameter_value"),
            ({"post_process": "/bin/sh"}, "parameter_not_allowed"),
            ({"foo_unknown_key": "1"}, "unknown_parameter"),
        ]
        for overrides, code in cases:
            r = submit(APP, ["cube-20mm-invented.stl"], overrides)
            key = next(iter(overrides))
            assert r.status_code == 400, r.text
            assert r.json() == {"error": code, "parameter": key}, r.text
        return f"{len(cases)} cases"

    @check("two STLs sliced on one plate, with statistics")
    def _() -> str:
        r = submit(APP, ["cube-20mm-invented.stl", "pyramid-15mm-invented.stl"])
        assert r.status_code == 202, r.text
        job = wait(APP, r.json()["id"])
        assert job["state"] == "done", job
        stats = job["stats"]
        assert stats["print_time_s"] and stats["filament_g"] and stats["filament_mm"], stats
        g = http(APP).get(f"{APP}/api/jobs/{job['id']}/gcode", timeout=30)
        assert g.status_code == 200 and g.text.count("EXCLUDE_OBJECT_DEFINE ") == 2
        state["job"] = job
        state["gcode"] = g.text
        return f"{job['gcode_name']}, {stats['print_time_s']} s, {stats['filament_g']} g"

    @check("the plate shown is the plate printed (D27): mesh centres = G-code centres")
    def _() -> str:
        job = state["job"]
        mesh = http(APP).get(f"{APP}/api/jobs/{job['id']}/plate", timeout=30)
        assert mesh.status_code == 200, mesh.text
        shown, printed = mesh_centres(mesh.content), gcode_centres(state["gcode"])
        assert len(shown) == len(printed) == 2, (shown, printed)
        for a, b in zip(shown, printed, strict=True):
            assert abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01, (shown, printed)
        return ", ".join(f"({x:.2f}, {y:.2f})" for x, y in printed)

    @check("G-code preview (D28): one layer per ;LAYER_CHANGE, a fraction of the size")
    def _() -> str:
        job = state["job"]
        r = http(APP).get(f"{APP}/api/jobs/{job['id']}/preview", timeout=60)
        assert r.status_code == 200 and r.content[:4] == b"PSGP", r.text[:200]
        sys.path.insert(0, str(ROOT / "tests"))
        from preview_codec import decode_preview

        preview = decode_preview(r.content)
        layers = state["gcode"].count(";LAYER_CHANGE")
        assert len(preview.layers) == layers, (len(preview.layers), layers)
        assert "External perimeter" in preview.types, preview.types
        return f"{layers} layers, {len(r.content)} bytes for a {len(state['gcode'])} byte G-code"

    @check("new settings re-arrange without a new upload or conversion (D27)")
    def _() -> str:
        r = submit(APP, ["cube-20mm-invented.stl", "pyramid-15mm-invented.stl"])
        job_id = r.json()["id"]
        wait_ready(APP, job_id)
        before = mesh_centres(http(APP).get(f"{APP}/api/jobs/{job_id}/plate", timeout=30).content)
        ids = preset_ids(APP)
        r = http(APP).put(
            f"{APP}/api/jobs/{job_id}/config",
            json={**ids, "overrides": {"brim_width": "20"}},
            timeout=30,
        )
        assert r.status_code == 202 and r.json()["state"] == "preparing", r.text
        job = wait(APP, job_id)
        assert job["state"] == "done", job
        after = mesh_centres(http(APP).get(f"{APP}/api/jobs/{job_id}/plate", timeout=30).content)
        gcode = http(APP).get(f"{APP}/api/jobs/{job_id}/gcode", timeout=30).text
        assert config_block(gcode).get("brim_width") == "20"
        assert _spread(after) > _spread(before) + 30, (before, after)
        printed = gcode_centres(gcode)
        for a, b in zip(after, printed, strict=True):
            assert abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01, (after, printed)
        return f"parts {_spread(before):.1f} -> {_spread(after):.1f} mm apart"

    @check("a part larger than the bed is refused before slicing, with a code")
    def _() -> str:
        files = [("files", ("box-300-invented.stl", invented_box_stl(300), "application/sla"))]
        r = http(APP).post(f"{APP}/api/jobs", data=preset_ids(APP), files=files, timeout=60)
        assert r.status_code == 202, r.text
        job = wait_ready(APP, r.json()["id"])
        assert job["state"] == "ready" and job["plate_error"] == "model_too_tall", job
        r = http(APP).post(f"{APP}/api/jobs/{job['id']}/slice", timeout=10)
        assert r.status_code == 409 and r.json() == {"error": "job_not_ready"}
        return str(job["plate_error"])

    @check("Upload reaches Moonraker with key, path, checksum, print=false")
    def _() -> str:
        httpx.post(f"{MOONRAKER}/_reset")
        job = state["job"]
        r = http(APP).post(f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=60)
        assert r.json() == {"ok": True, "print_started": False}, r.text
        (up,) = received()
        assert up["filename"] == job["gcode_name"]
        assert up["fields"]["print"] == "false" and up["fields"]["path"] == "e2e"
        assert up["fields"]["root"] == "gcodes" and up["fields"]["checksum"] == up["sha256"]
        return f"{up['size']} bytes"

    @check("Upload and print sends print=true")
    def _() -> str:
        job = state["job"]
        r = http(APP).post(f"{APP}/api/jobs/{job['id']}/send", json={"print": True}, timeout=60)
        assert r.json() == {"ok": True, "print_started": True}, r.text
        assert received()[-1]["fields"]["print"] == "true"
        return ""

    @check("malformed STL gives model_invalid")
    def _() -> str:
        job = wait(APP, submit(APP, ["malformed-invented.stl"]).json()["id"])
        assert job["state"] == "error" and job["error"] == "model_invalid", job
        return ""

    @check("Moonraker down gives printer_unreachable, then recovers")
    def _() -> str:
        job = state["job"]
        subprocess.run([*COMPOSE, "stop", "moonraker"], check=True, capture_output=True)
        try:
            r = http(APP).post(
                f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=90
            )
            assert r.status_code == 502 and r.json() == {"error": "printer_unreachable"}, r.text
        finally:
            subprocess.run([*COMPOSE, "start", "moonraker"], check=True, capture_output=True)
        for _ in range(30):
            try:
                httpx.get(f"{MOONRAKER}/server/info", timeout=2)
                break
            except httpx.TransportError:
                time.sleep(1)
        r = http(APP).post(f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=60)
        assert r.json()["ok"] is True, r.text
        return ""

    @check("no MOONRAKER_URL: warning shown, slicing works, send disabled")
    def _() -> str:
        cfg = http(NOPRINTER).get(f"{NOPRINTER}/api/config").json()
        assert cfg["printer_configured"] is False
        assert "moonraker_url_missing" in cfg["warnings"]
        assert "retention_hours_invalid" in cfg["warnings"] and cfg["retention_hours"] == 24
        assert "profile_file_not_bundle" in cfg["warnings"]  # single-file profiles (D22)
        job = wait(NOPRINTER, submit(NOPRINTER, ["cube-20mm-invented.stl"]).json()["id"])
        assert job["state"] == "done", job
        r = http(NOPRINTER).post(f"{NOPRINTER}/api/jobs/{job['id']}/send", json={"print": False})
        assert r.status_code == 503 and r.json() == {"error": "printer_not_configured"}
        return ", ".join(cfg["warnings"])

    @check("login: every data call needs the session, wrong password refused (D52)")
    def _() -> str:
        anonymous = httpx.Client(timeout=10)
        for path in ("/api/config", "/api/profiles", f"/api/jobs/{state['job']['id']}/gcode"):
            r = anonymous.get(f"{APP}{path}")
            assert r.status_code == 401 and r.json() == {"error": "auth_required"}, (path, r.text)
        assert anonymous.get(f"{APP}/api/session").json() == {"state": "login"}
        r = anonymous.post(f"{APP}/api/session", json={**LOGIN, "password": "wrong"})
        assert r.status_code == 401 and r.json() == {"error": "login_failed"}, r.text
        r = anonymous.post(f"{APP}/api/session", json=LOGIN)
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
        r = anonymous.post(f"{APP}/api/session", json=LOGIN, headers={"x-forwarded-proto": "https"})
        assert "secure" in r.headers["set-cookie"].lower()
        anonymous.delete(f"{APP}/api/session")
        return ""

    @check("password from a *_FILE secret works (D52)")
    def _() -> str:
        assert http(NOPRINTER).get(f"{NOPRINTER}/api/session").json() == {"state": "ok"}
        return ""

    @check("no credentials: blocked, only health and session answer (D52)")
    def _() -> str:
        blocked = httpx.Client(timeout=10)
        state_ = blocked.get(f"{NOAUTH}/api/session").json()
        assert state_ == {"state": "blocked", "problems": ["auth_not_configured"]}, state_
        r = blocked.get(f"{NOAUTH}/api/config")
        assert r.status_code == 503 and r.json() == {"error": "auth_not_configured"}
        assert blocked.post(f"{NOAUTH}/api/session", json=LOGIN).status_code == 503
        assert blocked.get(f"{NOAUTH}/api/health").json() == {"status": "ok"}
        return ""

    @check("cross-origin writes refused, security headers on every answer (D55)")
    def _() -> str:
        job = state["job"]
        r = http(APP).post(
            f"{APP}/api/jobs/{job['id']}/send",
            json={"print": True},
            headers={"sec-fetch-site": "cross-site"},
        )
        assert r.status_code == 403 and r.json() == {"error": "cross_origin"}, r.text
        r = http(APP).post(
            f"{APP}/api/jobs/{job['id']}/slice", headers={"origin": "http://evil.example"}
        )
        assert r.status_code == 403, r.text
        for path in ("/", "/api/health", "/api/config", "/sw.js"):
            headers = http(APP).get(f"{APP}{path}").headers
            assert "default-src 'self'" in headers["content-security-policy"], path
            assert headers["x-frame-options"] == "DENY", path
            assert headers["x-content-type-options"] == "nosniff", path
        worker = http(APP).get(f"{APP}/sw.js").text
        assert 'const CACHE = "pocketslicer-dev"' not in worker  # pinned by the build (D55)
        return ""

    @check("app runs hardened (non-root, read-only root, no capabilities)")
    def _() -> str:
        out = subprocess.run(
            [
                *COMPOSE,
                "exec",
                "-T",
                "pocketslicer",
                "sh",
                "-c",
                "id -u; awk '$2==\"/\"{print $4}' /proc/self/mounts; grep CapBnd /proc/self/status",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        assert out[0] == "10001" and out[1].startswith("ro") and out[-1] == "0000000000000000", out
        return f"uid {out[0]}, root {out[1].split(',')[0]}, CapBnd {out[-1]}"

    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{'  — ' + detail if detail else ''}")
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"== RESULT: {len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
