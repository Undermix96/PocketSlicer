"""Independent verification of D26 (engine refusal reason). Invented data only."""

from __future__ import annotations

import pytest

from pocketslicer.domain.cli_args import classify_result, engine_reason
from pocketslicer.domain.jobs import SliceError

BOOST = "[2026-12-01 10:00:00.123456] [0x00007f1234567890] [error]   "


# --- classification -------------------------------------------------------------------------


def test_progress_only_tail_is_no_output() -> None:
    tail = "10 => Processing triangulated mesh\n90 => Exporting G-code to /data/x.gcode\n\n  \n"
    assert classify_result(0, False, False, tail) is SliceError.NO_OUTPUT


def test_export_notice_only_is_no_output() -> None:
    tail = "Slicing result exported to /data/jobs/a/out.gcode\n\n"
    assert classify_result(0, False, False, tail) is SliceError.NO_OUTPUT


def test_control_chars_only_is_no_output() -> None:
    assert classify_result(0, False, False, "\x1b\x07\x00\n\t\n") is SliceError.NO_OUTPUT


@pytest.mark.parametrize("code", [-11, 139, None])
def test_crash_with_refusal_text_is_not_rejected(code: int | None) -> None:
    tail = "Layer height can't be greater than nozzle diameter"
    assert classify_result(code, False, False, tail) is SliceError.ENGINE_CRASH


def test_timeout_with_refusal_text_is_timeout() -> None:
    tail = "Error: The composite configation is not valid: Invalid value for --layer-height"
    assert classify_result(0, True, False, tail) is SliceError.ENGINE_TIMEOUT
    assert classify_result(1, True, False, tail) is SliceError.ENGINE_TIMEOUT


def test_exit1_model_and_config_error_is_model_invalid() -> None:
    tail = (
        "Error: The composite configation is not valid: Invalid value for --layer-height\n"
        + BOOST
        + "/data/jobs/a/models/cube.stl: Loading of a model file failed."
    )
    assert classify_result(1, False, False, tail) is SliceError.MODEL_INVALID


def test_exit1_unknown_message_is_engine_failed() -> None:
    assert classify_result(1, False, False, "Something odd happened") is SliceError.ENGINE_FAILED


def test_success_wins_over_message() -> None:
    assert classify_result(0, False, True, "All objects are outside of the print volume.") is None


# --- sanitization ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "/data/jobs/abc/models/cube.stl: failed",
        'Error while reading config file "/data/jobs/abc/config.ini": bad',
        r"C:\Users\Someone\Desktop\cube.stl: failed",
        "see file:///data/jobs/abc/x.ini for details",
        "(/data/jobs/abc/config.ini)",
    ],
)
def test_no_job_path_survives(line: str) -> None:
    reason = engine_reason(line, ["cube.stl"])
    assert reason is not None
    assert "/data" not in reason and "jobs" not in reason and "abc" not in reason
    assert "Users" not in reason and "Someone" not in reason


def test_quoted_path_with_spaces_fully_removed() -> None:
    reason = engine_reason('Error while reading config file "/data/my jobs/abc/config.ini": bad')
    assert reason is not None
    assert "abc" not in reason and "config.ini" not in reason


def test_trailing_punctuation_kept() -> None:
    assert engine_reason("/x/y/cube.stl: Loading failed.") == "<path>: Loading failed."


def test_units_and_ratios_kept() -> None:
    line = "Speed 50 mm/s and/or 0.4/0.2 too low"
    assert engine_reason(line) == line


@pytest.mark.parametrize(
    ("name", "line"),
    [
        # PrusaSlicer 2.9.7 names an object after the full file name (Format/STL.cpp, load_stl)
        # and labels it with "." -> "_" in the G-code, so those are the forms in its messages.
        ("Secret_Bracket.stl", "Object SECRET_BRACKET.STL is outside of the print volume."),
        ("Secret_Bracket.stl", "Object secret_bracket.STL is outside."),
        ("a+b(c).stl", "Object a+b(c).stl is outside."),
        ("x.y.z.stl", "Object x_y_z_stl is outside."),
    ],
)
def test_model_names_and_stems_removed(name: str, line: str) -> None:
    reason = engine_reason(line, [name])
    assert reason is not None
    stem = name.rsplit(".", 1)[0]
    assert stem.lower() not in reason.lower()
    assert "<model>" in reason


def test_full_name_and_label_are_removed_but_not_the_bare_stem() -> None:
    # D26 as decided after this review: file names and their G-code label form are replaced, at
    # any length; bare stems are not, so engine words stay readable ("Layer.stl" vs "Layer height").
    reason = engine_reason("Object ab.stl (ab_stl) is outside of the print volume.", ["ab.stl"])
    assert reason == "Object <model> (<model>) is outside of the print volume."
    assert engine_reason("Layer height is too big", ["Layer.stl"]) == "Layer height is too big"


@pytest.mark.parametrize(
    ("name", "line", "word"),
    [
        ("Layer.stl", "Layer height can't be greater than nozzle diameter", "Layer height"),
        ("top.stl", "top_infill_extrusion_width=0.4 mm is too low", "top_infill_extrusion_width"),
        ("Nozz.stl", "First layer height can't be greater than nozzle diameter", "nozzle"),
        ("model.stl", "Object model.stl is outside.", "Object <model> is"),
        ("path.stl", "/x/y/z.ini: bad", "<path>"),
    ],
)
def test_model_name_does_not_mangle_engine_words(name: str, line: str, word: str) -> None:
    # D26: the detail is useful because "it names the exact setting"; a model name that is a
    # substring of an engine word must not destroy that word or the placeholders.
    reason = engine_reason(line, [name])
    assert reason is not None
    assert word in reason


def test_printable_and_length() -> None:
    line = "\x1b[31mBad\x07 value\x00 " + "x" * 1000
    reason = engine_reason(line)
    assert reason is not None
    assert len(reason) <= 300
    assert all(c.isprintable() for c in reason)


def test_boost_prefix_stripped_and_last_meaningful_line() -> None:
    tail = BOOST + "Layer height can't be greater than nozzle diameter\n90 => Exporting\n\n"
    assert engine_reason(tail) == "Layer height can't be greater than nozzle diameter"


def test_html_passes_as_text() -> None:
    # The page uses textContent; the API just carries the text.
    assert engine_reason("<img src=x onerror=alert(1)>") == "<img src=x onerror=alert(1)>"
