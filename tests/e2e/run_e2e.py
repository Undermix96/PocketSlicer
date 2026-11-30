"""End-to-end checks against the running e2e stack (tests/e2e/compose.e2e.yaml).

Runs on the host: `uv run python tests/e2e/run_e2e.py`. Prints PASS/FAIL per check and exits 1 if
any check fails. Uses only invented fixtures (engine/test/fixtures).
"""

from __future__ import annotations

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
MOONRAKER = "http://127.0.0.1:27125"

results: list[tuple[str, bool, str]] = []


def check(name: str) -> Callable[[Callable[[], str | None]], None]:
    def run(fn: Callable[[], str | None]) -> None:
        try:
            detail = fn() or ""
            results.append((name, True, detail))
        except Exception as exc:
            results.append((name, False, f"{type(exc).__name__}: {exc}"))

    return run


def submit(base: str, names: list[str], profile: str = "printer-invented.ini") -> httpx.Response:
    files = [("files", (n, (FIXTURES / n).read_bytes(), "application/octet-stream")) for n in names]
    return httpx.post(f"{base}/api/jobs", data={"profile": profile}, files=files, timeout=60)


def wait(base: str, job_id: str) -> dict[str, Any]:
    for _ in range(600):
        job: dict[str, Any] = httpx.get(f"{base}/api/jobs/{job_id}", timeout=10).json()
        if job["state"] in ("done", "error"):
            return job
        time.sleep(0.5)
    raise AssertionError("job did not finish")


def received() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = httpx.get(f"{MOONRAKER}/_received", timeout=10).json()
    return data


def main() -> int:
    state: dict[str, Any] = {}

    @check("health and config, no secret in responses")
    def _() -> str:
        assert httpx.get(f"{APP}/api/health").json() == {"status": "ok"}
        cfg = httpx.get(f"{APP}/api/config").json()
        assert cfg["printer_configured"] is True and cfg["warnings"] == [], cfg
        for path in ("/api/config", "/api/profiles", "/"):
            assert "invented-e2e-key" not in httpx.get(f"{APP}{path}").text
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

    @check("profiles listed (only .ini)")
    def _() -> str:
        profiles = httpx.get(f"{APP}/api/profiles").json()["profiles"]
        assert profiles == ["override-invented.ini", "printer-invented.ini"], profiles
        return ", ".join(profiles)

    @check("two STLs sliced on one plate, with statistics")
    def _() -> str:
        r = submit(APP, ["cube-20mm-invented.stl", "pyramid-15mm-invented.stl"])
        assert r.status_code == 202, r.text
        job = wait(APP, r.json()["id"])
        assert job["state"] == "done", job
        stats = job["stats"]
        assert stats["print_time_s"] and stats["filament_g"] and stats["filament_mm"], stats
        g = httpx.get(f"{APP}/api/jobs/{job['id']}/gcode", timeout=30)
        assert g.status_code == 200 and g.text.count("EXCLUDE_OBJECT_DEFINE ") == 2
        state["job"] = job
        return f"{job['gcode_name']}, {stats['print_time_s']} s, {stats['filament_g']} g"

    @check("Upload reaches Moonraker with key, path, checksum, print=false")
    def _() -> str:
        httpx.post(f"{MOONRAKER}/_reset")
        job = state["job"]
        r = httpx.post(f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=60)
        assert r.json() == {"ok": True, "print_started": False}, r.text
        (up,) = received()
        assert up["filename"] == job["gcode_name"]
        assert up["fields"]["print"] == "false" and up["fields"]["path"] == "e2e"
        assert up["fields"]["root"] == "gcodes" and up["fields"]["checksum"] == up["sha256"]
        return f"{up['size']} bytes"

    @check("Upload and print sends print=true")
    def _() -> str:
        job = state["job"]
        r = httpx.post(f"{APP}/api/jobs/{job['id']}/send", json={"print": True}, timeout=60)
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
            r = httpx.post(f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=90)
            assert r.status_code == 502 and r.json() == {"error": "printer_unreachable"}, r.text
        finally:
            subprocess.run([*COMPOSE, "start", "moonraker"], check=True, capture_output=True)
        for _ in range(30):
            try:
                httpx.get(f"{MOONRAKER}/server/info", timeout=2)
                break
            except httpx.TransportError:
                time.sleep(1)
        r = httpx.post(f"{APP}/api/jobs/{job['id']}/send", json={"print": False}, timeout=60)
        assert r.json()["ok"] is True, r.text
        return ""

    @check("no MOONRAKER_URL: warning shown, slicing works, send disabled")
    def _() -> str:
        cfg = httpx.get(f"{NOPRINTER}/api/config").json()
        assert cfg["printer_configured"] is False
        assert "moonraker_url_missing" in cfg["warnings"]
        assert "retention_hours_invalid" in cfg["warnings"] and cfg["retention_hours"] == 24
        job = wait(NOPRINTER, submit(NOPRINTER, ["cube-20mm-invented.stl"]).json()["id"])
        assert job["state"] == "done", job
        r = httpx.post(f"{NOPRINTER}/api/jobs/{job['id']}/send", json={"print": False})
        assert r.status_code == 503 and r.json() == {"error": "printer_not_configured"}
        return ", ".join(cfg["warnings"])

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
