"""Independent re-check of the D26 engine reason sanitizer (verify6). Invented names only."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

from pocketslicer.adapters.prusaslicer_cli import PrusaSlicerCli
from pocketslicer.domain.cli_args import classify_result, engine_reason
from pocketslicer.domain.jobs import SliceError

ENGINE_WORDS = [
    "Layer height can't be greater than nozzle diameter",
    "top_infill_extrusion_width=0.1 mm is too low to be printable at a layer height 0.5 mm",
    "perimeter_extrusion_width=0.1 mm is too low to be printable at a layer height 0.2 mm",
    "Invalid value provided for parameter layer_height: abc",
    "Some objects are too tall and cannot be printed without extruder collisions.",
]
TRICKY_NAMES = [
    "Layer.stl",
    "top.stl",
    "Nozz.stl",
    "nozzle.stl",
    "height.stl",
    "diameter.stl",
    "model.stl",
    "path.stl",
    "layer_height.stl",
    "top_infill_extrusion_width.stl",
    "too.stl",
    "be.3mf",
]


@pytest.mark.parametrize("text", ENGINE_WORDS)
def test_engine_words_survive_any_model_name(text: str) -> None:
    assert engine_reason(text, TRICKY_NAMES) == text


@pytest.mark.parametrize("name", TRICKY_NAMES)
def test_every_name_and_label_form_is_replaced(name: str) -> None:
    label = name.replace(".", "_")
    for form in (name, label, name.upper(), label.title()):
        reason = engine_reason(f"Object {form} is outside of the print volume.", TRICKY_NAMES)
        assert reason == "Object <model> is outside of the print volume.", form


def test_placeholders_are_never_corrupted() -> None:
    names = ["model.stl", "path.stl", "model_stl.stl", "lt.stl", "gt.stl"]
    tail = "/data/jobs/abc/models/path.stl: model.stl and path_stl and model_stl and lt.stl gt.stl"
    reason = engine_reason(tail, names)
    assert reason == "<path>: <model> and <model> and <model> and <model> <model>"


def test_names_inside_other_words_stay() -> None:
    names = ["a.stl", "cube.stl"]
    assert engine_reason("cube-2.stl and xcube.stl and data.stl", names) == (
        "cube-2.stl and xcube.stl and data.stl"
    )


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ('Error "/data/my jobs/abc/config.ini": bad', "Error <path>: bad"),
        ('Error "/data/my jobs/abc/config.ini". Next', "Error <path>. Next"),
        ("see (/data/jobs/abc/models/a.stl).", "see (<path>)."),
        ("/data/jobs/abc/models/a.stl: failed", "<path>: failed"),
        ("files /data/jobs/abc/a.stl, /data/jobs/abc/b.stl; done", "files <path>, <path>; done"),
        ("C:\\jobs\\abc\\a.stl: failed", "<path>: failed"),
        ("speed 100 mm/s and/or more", "speed 100 mm/s and/or more"),
    ],
)
def test_paths(line: str, expected: str) -> None:
    assert engine_reason(line, ["a.stl", "b.stl"]) == expected


def test_no_job_path_survives_a_tab_before_it() -> None:
    # Control characters are dropped, which glues the path to the previous word, so the
    # "(?<!\w)" start-of-path rule no longer sees it: the job id stays in the reason.
    reason = engine_reason("Loading file\t/data/jobs/0123abcd/models/a.stl", ["a.stl"])
    assert reason is not None
    assert "0123abcd" not in reason and "/data" not in reason, reason


def test_bound_is_applied_after_sanitizing() -> None:
    reason = engine_reason("/data/jobs/" + "x" * 500 + "/a.stl failed", ["a.stl"])
    assert reason == "<path> failed"


@pytest.mark.parametrize(
    ("exit_code", "timed_out", "output_ok", "tail", "expected"),
    [
        (None, True, False, "Layer height can't be greater", SliceError.ENGINE_TIMEOUT),
        (139, False, False, "Invalid value provided for parameter x", SliceError.ENGINE_CRASH),
        (-11, False, False, "Invalid value provided for parameter x", SliceError.ENGINE_CRASH),
        (1, False, False, "Failed loading configuration file", SliceError.SLICE_REJECTED),
        (
            1,
            False,
            False,
            "x.stl: Loading of a model file failed.\nInvalid value provided for parameter y",
            SliceError.MODEL_INVALID,
        ),
        (0, False, False, "Slicing result exported to /x.gcode\n", SliceError.NO_OUTPUT),
        (0, False, True, "Layer height can't be greater", None),
    ],
)
def test_classification_regressions(
    exit_code: int | None, timed_out: bool, output_ok: bool, tail: str, expected: object
) -> None:
    assert classify_result(exit_code, timed_out, output_ok, tail) is expected


def _fake_engine(tmp_path: Path, message: str, code: int) -> tuple[str, ...]:
    script = tmp_path / "fake_engine.py"
    script.write_text(f"import sys\nprint({message!r})\nsys.exit({code})\n", encoding="utf-8")
    return (sys.executable, str(script))


async def test_app_log_has_no_3mf_object_names(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # Measured on the e2e stack (2026-12-01): a 3MF whose objects overlap makes 2.9.7 print
    # "[error] gcode path conflicts found between <obj A> and <obj B>" with the object names
    # stored inside the 3MF (not the file name), and that line becomes the logged reason.
    model = tmp_path / "plate.3mf"
    model.write_bytes(b"invented")
    msg = (
        "[2026-12-01 08:00:50.8] [0x7b] [error]   "
        "gcode path conflicts found between Mario Rossi and Q"
    )
    cli = PrusaSlicerCli(_fake_engine(tmp_path, msg, 0), timeout_s=30)
    with caplog.at_level(logging.INFO):
        outcome = await cli.slice(
            tmp_path / "p.ini", model, tmp_path / "out.gcode", tmp_path, [model.name]
        )
    assert outcome.error is SliceError.SLICE_REJECTED
    assert "Mario Rossi" not in caplog.text


async def test_app_log_never_holds_the_job_dir(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    model = tmp_path / "Layer.stl"
    model.write_bytes(b"invented")
    msg = f'Error "{tmp_path / "config.ini"}": Layer.stl Layer height bad'
    cli = PrusaSlicerCli(_fake_engine(tmp_path, msg, 0), timeout_s=30)
    with caplog.at_level(logging.INFO):
        outcome = await cli.slice(
            tmp_path / "p.ini", model, tmp_path / "out.gcode", tmp_path, [model.name]
        )
    assert outcome.detail == "Error <path>: <model> Layer height bad"
    assert str(tmp_path) not in caplog.text and "Layer.stl" not in caplog.text
