"""End-to-end checks against the running e2e stack (tests/e2e/compose.e2e.yaml).

Runs on the host: `uv run python tests/e2e/run_e2e.py`. Prints PASS/FAIL per check and exits 1 if
any check fails. Uses only invented fixtures (engine/test/fixtures).
"""

from __future__ import annotations

import json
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


SECRETS = (
    "invented-e2e-key",
    "invented-not-a-key",
    "invented-not-a-password",
    "/invented/script.sh",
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
    listed = httpx.get(f"{base}/api/profiles", timeout=10).json()
    return {t: listed[t][0]["id"] for t in ("printer", "filament", "print")}


def submit(base: str, names: list[str], overrides: dict[str, str] | None = None) -> httpx.Response:
    files = [("files", (n, (FIXTURES / n).read_bytes(), "application/octet-stream")) for n in names]
    data = {**preset_ids(base), "overrides": json.dumps(overrides or {})}
    return httpx.post(f"{base}/api/jobs", data=data, files=files, timeout=60)


def config_block(gcode: str) -> dict[str, str]:
    """The `; key = value` config block at the end of a G-code."""
    block = {}
    for line in gcode.splitlines()[-800:]:
        if line.startswith("; ") and " = " in line:
            key, value = line[2:].split(" = ", 1)
            block[key] = value
    return block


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
        texts = [httpx.get(f"{APP}{p}").text for p in ("/api/config", "/api/profiles", "/")]
        texts.append(httpx.get(f"{APP}/api/profiles/values", params=preset_ids(APP)).text)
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
        listed = httpx.get(f"{APP}/api/profiles").json()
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
        gcode = httpx.get(f"{APP}/api/jobs/{job['id']}/gcode", timeout=30).text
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
        assert "profile_file_not_bundle" in cfg["warnings"]  # single-file profiles (D22)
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
