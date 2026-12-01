"""PrusaSlicer CLI adapter against a fake binary, plus an optional run on the real engine."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from pocketslicer.adapters.prusaslicer_cli import PrusaSlicerCli, gcode_is_usable
from pocketslicer.domain.jobs import SliceError

FAKE = [sys.executable, str(Path(__file__).with_name("fake_prusaslicer.py"))]
FIXTURES = Path(__file__).parents[1] / "engine" / "test" / "fixtures"


def _models(tmp_path: Path, count: int) -> list[Path]:
    paths = []
    for i in range(count):
        p = tmp_path / f"m{i}.stl"
        p.write_text("solid invented\nendsolid invented\n", encoding="utf-8")
        paths.append(p)
    return paths


async def _run(
    tmp_path: Path,
    mode: str,
    *,
    monkeypatch: pytest.MonkeyPatch,
    count: int = 1,
    engine_timeout: float = 30,
) -> tuple[SliceError | None, Path]:
    monkeypatch.setenv("FAKE_MODE", mode)
    out = tmp_path / "out.gcode"
    engine = PrusaSlicerCli(FAKE, timeout_s=engine_timeout)
    outcome = await engine.slice(tmp_path / "p.ini", _models(tmp_path, count), out, tmp_path)
    return outcome.error, out


async def test_ok_single(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    error, out = await _run(tmp_path, "ok", monkeypatch=monkeypatch)
    assert error is None and gcode_is_usable(out)
    assert (tmp_path / "engine.log").exists()


async def test_several_models_do_not_trigger_merge_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error, _ = await _run(tmp_path, "merge_alone", count=3, monkeypatch=monkeypatch)
    assert error is None


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("crash", SliceError.ENGINE_CRASH),
        ("bad_model", SliceError.MODEL_INVALID),
        ("no_output", SliceError.NO_OUTPUT),
    ],
)
async def test_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: SliceError
) -> None:
    error, _ = await _run(tmp_path, mode, monkeypatch=monkeypatch)
    assert error is expected


async def test_timeout_kills_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    error, _ = await _run(tmp_path, "hang", engine_timeout=1, monkeypatch=monkeypatch)
    assert error is SliceError.ENGINE_TIMEOUT


def test_gcode_is_usable(tmp_path: Path) -> None:
    assert not gcode_is_usable(tmp_path / "missing.gcode")
    empty = tmp_path / "e.gcode"
    empty.write_bytes(b"")
    assert not gcode_is_usable(empty)
    comments = tmp_path / "c.gcode"
    comments.write_text("; only comments\nG28\n", encoding="utf-8")
    assert not gcode_is_usable(comments)


# --- Real engine (inside the app image only; D6: never compiled on the test VM) --------------

REAL = os.environ.get("POCKETSLICER_REAL_ENGINE") == "1" and shutil.which("prusa-slicer")


@pytest.mark.engine
@pytest.mark.skipif(not REAL, reason="real PrusaSlicer binary not available")
@pytest.mark.parametrize(
    "names", [["cube-20mm-invented.stl"], ["cube-20mm-invented.stl", "pyramid-15mm-invented.stl"]]
)
async def test_real_engine(tmp_path: Path, names: list[str]) -> None:
    out = tmp_path / "out.gcode"
    engine = PrusaSlicerCli(timeout_s=300)
    outcome = await engine.slice(
        FIXTURES / "printer-invented.ini", [FIXTURES / n for n in names], out, tmp_path
    )
    assert outcome.ok, (tmp_path / "engine.log").read_text(encoding="utf-8")
    text = out.read_text(encoding="utf-8")
    assert text.count("EXCLUDE_OBJECT_DEFINE ") == len(names)


@pytest.mark.engine
@pytest.mark.skipif(not REAL, reason="real PrusaSlicer binary not available")
async def test_real_engine_bad_model(tmp_path: Path) -> None:
    engine = PrusaSlicerCli(timeout_s=120)
    outcome = await engine.slice(
        FIXTURES / "printer-invented.ini",
        [FIXTURES / "malformed-invented.stl"],
        tmp_path / "out.gcode",
        tmp_path,
    )
    assert outcome.error is SliceError.MODEL_INVALID


@pytest.mark.engine
@pytest.mark.skipif(not REAL, reason="real PrusaSlicer binary not available")
async def test_real_engine_bundle_with_overrides(tmp_path: Path) -> None:
    # P4 (D22-D24): merged job config from the invented bundle; every override reaches the G-code.
    from pocketslicer.domain.presets import (
        PresetType,
        merge,
        parse_bundle,
        render_ini,
        validate_overrides,
    )
    from pocketslicer.option_schema import load_schema

    text = (FIXTURES / "bundle-invented.ini").read_text(encoding="utf-8")
    presets = {p.type: p.values for p in parse_bundle(text, "bundle-invented.ini").presets}
    base = merge(
        presets[PresetType.PRINTER], presets[PresetType.FILAMENT], presets[PresetType.PRINT]
    )
    overrides = {
        "layer_height": "0.15",
        "fill_density": "35%",
        "fill_pattern": "gyroid",
        "perimeters": "4",
        "support_material": "1",
        "brim_width": "5",
        "temperature": "222",
        "bed_temperature": "66",
    }
    checked = validate_overrides(overrides, base.keys(), load_schema())
    config = tmp_path / "config.ini"
    config.write_text(render_ini({**base, **checked}), encoding="utf-8")
    out = tmp_path / "out.gcode"
    outcome = await PrusaSlicerCli(timeout_s=300).slice(
        config, [FIXTURES / "cube-20mm-invented.stl"], out, tmp_path
    )
    assert outcome.ok, (tmp_path / "engine.log").read_text(encoding="utf-8")
    block = {}
    for line in out.read_text(encoding="utf-8").splitlines()[-800:]:
        if line.startswith("; ") and " = " in line:
            key, value = line[2:].split(" = ", 1)
            block[key] = value
    assert {k: block.get(k) for k in overrides} == overrides
    assert "M104 S222" in out.read_text(encoding="utf-8")
    log_text = (tmp_path / "engine.log").read_text(encoding="utf-8")
    assert "substituted" not in log_text


async def test_refusal_carries_a_sanitized_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    monkeypatch.setenv("FAKE_MODE", "rejected")
    model = tmp_path / "Private Name.stl"
    model.write_text("solid invented\nendsolid invented\n", encoding="utf-8")
    with caplog.at_level(logging.INFO):
        outcome = await PrusaSlicerCli(FAKE, timeout_s=30).slice(
            tmp_path / "p.ini", [model], tmp_path / "out.gcode", tmp_path
        )
    assert outcome.error is SliceError.SLICE_REJECTED
    assert outcome.detail == "Object <model> is outside of the print volume."
    assert "slice failed: error=slice_rejected" in caplog.text
    assert "Private Name" not in caplog.text and str(tmp_path) not in caplog.text


async def test_config_error_is_a_refusal_without_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    with caplog.at_level(logging.INFO):
        error, _ = await _run(tmp_path, "config_invalid", monkeypatch=monkeypatch)
    assert error is SliceError.SLICE_REJECTED
    assert "reason=Error while reading config file <path>" in caplog.text
    assert str(tmp_path) not in caplog.text


async def test_other_failures_log_a_reason_but_carry_no_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    monkeypatch.setenv("FAKE_MODE", "bad_model")
    with caplog.at_level(logging.INFO):
        outcome = await PrusaSlicerCli(FAKE, timeout_s=30).slice(
            tmp_path / "p.ini", _models(tmp_path, 1), tmp_path / "out.gcode", tmp_path
        )
    assert outcome.error is SliceError.MODEL_INVALID and outcome.detail is None
    assert "reason=<path>: Loading of a model file failed." in caplog.text


@pytest.mark.engine
@pytest.mark.skipif(not REAL, reason="real PrusaSlicer binary not available")
async def test_real_engine_refusal_reason(tmp_path: Path) -> None:
    # Owner's P4 test (2026-12-01): a layer height above the nozzle gives exit 0 and no G-code.
    from pocketslicer.domain.presets import PresetType, job_config, merge, parse_bundle, render_ini

    text = (FIXTURES / "bundle-invented.ini").read_text(encoding="utf-8")
    presets = {p.type: p.values for p in parse_bundle(text, "bundle-invented.ini").presets}
    base = merge(
        presets[PresetType.PRINTER], presets[PresetType.FILAMENT], presets[PresetType.PRINT]
    )
    config = tmp_path / "config.ini"
    config.write_text(render_ini(job_config(base, {"layer_height": "0.5"})), encoding="utf-8")
    outcome = await PrusaSlicerCli(timeout_s=300).slice(
        config, [FIXTURES / "cube-20mm-invented.stl"], tmp_path / "out.gcode", tmp_path
    )
    assert outcome.error is SliceError.SLICE_REJECTED
    assert outcome.detail == "Layer height can't be greater than nozzle diameter"
