"""Invariants of the pure domain rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath as P

import pytest

from pocketslicer.domain.cli_args import build_prepare_args, build_slice_args, classify_result
from pocketslicer.domain.gcode_stats import parse_duration, parse_stats
from pocketslicer.domain.jobs import InvalidTransitionError, Job, JobState, SliceError
from pocketslicer.domain.names import gcode_name, model_extension, safe_stem, unique_model_names

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def _job() -> Job:
    return Job(
        id="a" * 32,
        created_at=NOW,
        presets={},
        overrides={},
        models=["m.stl"],
        gcode_name="m.gcode",
    )


# --- CLI arguments -------------------------------------------------------------------------


def test_prepare_merges_without_arranging() -> None:
    args = build_prepare_args([P("a.stl"), P("b.3mf")], P("model.3mf"), P("d"))
    assert args[0] == "--export-3mf"
    # D27: the app arranges; the engine must keep file coordinates and never slice here.
    assert "--merge" in args and "--dont-arrange" in args
    assert "--no-dont-arrange" not in args and "--export-gcode" not in args
    assert "--load" not in args
    assert args[args.index("--output") + 1] == "model.3mf"
    assert args[-2:] == ["a.stl", "b.3mf"]


def test_prepare_needs_models() -> None:
    with pytest.raises(ValueError):
        build_prepare_args([], P("model.3mf"), P("d"))


@pytest.mark.parametrize("threads", [None, 4])
def test_slice_never_arranges_or_merges(threads: int | None) -> None:
    args = build_slice_args(P("p.ini"), P("plate.3mf"), P("o.gcode"), P("d"), threads=threads)
    # D27: the engine slices the plate the viewer showed; R11: --merge can crash a slice.
    assert "--dont-arrange" in args
    assert "--merge" not in args and "--no-dont-arrange" not in args
    assert args[-1] == "plate.3mf"
    assert args[args.index("--load") + 1] == "p.ini"
    assert args[args.index("--output") + 1] == "o.gcode"
    assert args[args.index("--datadir") + 1] == "d"
    assert ("--threads" in args) == (threads is not None)


# --- Result classification (R11) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("exit_code", "timed_out", "output_ok", "log", "expected"),
    [
        (0, False, True, "", None),
        (0, False, False, "", SliceError.NO_OUTPUT),
        (139, False, True, "", SliceError.ENGINE_CRASH),
        (-11, False, True, "", SliceError.ENGINE_CRASH),
        (None, False, True, "", SliceError.ENGINE_CRASH),
        (0, True, True, "", SliceError.ENGINE_TIMEOUT),
        (1, False, False, "x: Loading of a model file failed.", SliceError.MODEL_INVALID),
        (1, False, False, "something else", SliceError.ENGINE_FAILED),
    ],
)
def test_classify_result(
    exit_code: int | None, timed_out: bool, output_ok: bool, log: str, expected: SliceError | None
) -> None:
    assert classify_result(exit_code, timed_out, output_ok, log) == expected


def test_success_requires_output_whatever_the_exit_code() -> None:
    for code in range(256):
        if classify_result(code, False, False, "") is None:
            pytest.fail(f"exit {code} without G-code counted as success")


# --- G-code statistics (lines measured on 2.9.7, docs/ENGINE.md §3.3) ----------------------

MEASURED = """\
; filament used [mm] = 1487.15
; filament used [cm3] = 3.58
; filament used [g] = 4.44
; total filament used [g] = 4.44
; estimated printing time (normal mode) = 19m 49s
; estimated first layer printing time (normal mode) = 46s
""".splitlines(keepends=True)


def test_parse_measured_stats() -> None:
    stats = parse_stats(MEASURED)
    assert stats.print_time_s == 19 * 60 + 49
    assert stats.filament_mm == pytest.approx(1487.15)
    assert stats.filament_g == pytest.approx(4.44)
    assert stats.filament_cm3 == pytest.approx(3.58)


def test_parse_stats_sums_extruders_and_tolerates_missing() -> None:
    stats = parse_stats(["; filament used [mm] = 10.5, 2.5\r\n"])
    assert stats.filament_mm == pytest.approx(13.0)
    assert stats.print_time_s is None and stats.filament_g is None


def test_parse_stats_bad_number_gives_none() -> None:
    assert parse_stats(["; filament used [g] = abc\n"]).filament_g is None


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("19m 49s", 1189), ("1d 2h 3m 4s", 93784), ("46s", 46), ("2h", 7200), ("n/a", None)],
)
def test_parse_duration(text: str, seconds: int | None) -> None:
    assert parse_duration(text) == seconds


# --- Names ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["../../etc/passwd.stl", "..\\x.stl", ".hidden.stl", "a b/c?.STL", "ünïcode.3MF"]
)
def test_unique_names_are_safe(name: str) -> None:
    (result,) = unique_model_names([name])
    assert "/" not in result and "\\" not in result
    assert not result.startswith(".")
    assert result.endswith((".stl", ".3mf"))
    assert all(c.isalnum() or c in "._-" for c in result)


def test_unique_names_resolve_duplicates_case_insensitively() -> None:
    names = unique_model_names(["Part.stl", "part.STL", "part.stl"])
    assert len({n.lower() for n in names}) == 3


def test_unsupported_type_rejected() -> None:
    assert model_extension("model.obj") is None
    assert model_extension(".stl") is None
    with pytest.raises(ValueError):
        unique_model_names(["model.step"])


def test_safe_stem_never_empty() -> None:
    assert safe_stem("???.stl") == "model"


def test_gcode_name() -> None:
    assert gcode_name(["cube.stl"], "0123456789abcdef") == "cube_01234567.gcode"
    assert gcode_name(["cube.stl", "b.stl", "c.stl"], "0123456789") == "cube_plus2_01234567.gcode"


# --- Job transitions -----------------------------------------------------------------------


LATER = NOW + timedelta(minutes=5)


def _ready_job() -> Job:
    job = _job()
    job.ready(NOW)
    return job


def test_job_happy_path() -> None:
    job = _job()
    assert job.state is JobState.PREPARING and job.is_busy and not job.prepared
    job.ready(NOW)
    assert job.prepared and job.sliceable and not job.is_busy
    job.queue(NOW)
    job.start()
    job.finish(LATER)
    assert job.state is JobState.DONE and job.is_final and job.finished_at == LATER
    assert job.last_activity() == LATER


def test_new_settings_after_a_slice_rearrange_without_upload() -> None:
    job = _ready_job()
    job.queue(NOW)
    job.start()
    job.fail(SliceError.SLICE_REJECTED, NOW, "Too tall.")
    job.rearrange(LATER)
    assert job.state is JobState.PREPARING
    assert job.error is None and job.error_detail is None and job.finished_at is None
    job.ready(LATER, "plate_full")
    assert not job.sliceable
    with pytest.raises(InvalidTransitionError):
        job.queue(LATER)


def test_conversion_failure_is_final() -> None:
    job = _job()
    job.fail(SliceError.MODEL_INVALID, NOW)
    assert job.state is JobState.ERROR and job.error is SliceError.MODEL_INVALID
    with pytest.raises(InvalidTransitionError):
        job.rearrange(LATER)


@pytest.mark.parametrize("final", [JobState.DONE, JobState.ERROR])
def test_final_states_cannot_slice_again_directly(final: JobState) -> None:
    job = _ready_job()
    job.queue(NOW)
    job.start()
    if final is JobState.DONE:
        job.finish(NOW)
    else:
        job.fail(SliceError.NO_OUTPUT, NOW)
    for step in (job.start, lambda: job.queue(NOW), lambda: job.finish(NOW)):
        with pytest.raises(InvalidTransitionError):
            step()


def test_preparing_cannot_slice_or_finish() -> None:
    for step in (_job().start, lambda: _job().finish(NOW), lambda: _job().queue(NOW)):
        with pytest.raises(InvalidTransitionError):
            step()


# --- Engine refusal reason (D26) -----------------------------------------------------------

from pocketslicer.domain.cli_args import engine_reason  # noqa: E402


def test_reason_is_the_last_meaningful_line() -> None:
    tail = "10 => Processing\nLayer height can't be greater than nozzle diameter\n90 => Export\n"
    assert engine_reason(tail) == "Layer height can't be greater than nozzle diameter"
    assert engine_reason("Slicing result exported to /data/x.gcode\n") is None
    assert engine_reason("") is None


def test_reason_has_no_paths_or_model_names() -> None:
    # On-disk model names use only [A-Za-z0-9._-] (domain/names.py), so their paths have no blanks.
    tail = (
        "[2026-12-01 07:42:42.2] [0x00007d] [error]   Something is wrong with this ASCII STL! \n"
        "/data/jobs/abc/models/Holiday_Photo_Frame.stl: Loading of a model file failed.\n"
        'Error while reading config file "/data/my jobs/abc/config.ini": bad\n'
        "Object holiday_photo_frame_stl is too tall.\n"
    )
    names = ["Holiday_Photo_Frame.stl"]
    assert engine_reason(tail, names) == "Object <model> is too tall."  # G-code label form
    lines = tail.splitlines()
    assert engine_reason(lines[1], names) == "<path>: Loading of a model file failed."
    assert engine_reason(lines[2], names) == "Error while reading config file <path>: bad"
    first_three = "\n".join(tail.splitlines()[:3])
    assert engine_reason(first_three, names) == "Error while reading config file <path>: bad"
    assert engine_reason(tail.splitlines()[0], names) == "Something is wrong with this ASCII STL!"
    assert engine_reason("speed 100 mm/s and/or more", names) == "speed 100 mm/s and/or more"


def test_reason_is_bounded_and_printable() -> None:
    reason = engine_reason("x\x00y" + "z" * 1000)
    assert reason is not None and len(reason) == 300 and "\x00" not in reason


@pytest.mark.parametrize(
    ("exit_code", "output_ok", "tail", "expected"),
    [
        (
            0,
            False,
            "Layer height can't be greater than nozzle diameter\n",
            SliceError.SLICE_REJECTED,
        ),
        (0, False, "", SliceError.NO_OUTPUT),
        (0, False, "10 => Processing\n", SliceError.NO_OUTPUT),
        (1, False, "Error: The composite configation is not valid: x\n", SliceError.SLICE_REJECTED),
        (
            1,
            False,
            "Invalid value provided for parameter layer_height: abc\n",
            SliceError.SLICE_REJECTED,
        ),
        (1, False, "a.stl: Loading of a model file failed.\n", SliceError.MODEL_INVALID),
        (1, False, "something else\n", SliceError.ENGINE_FAILED),
        (0, True, "anything\n", None),
    ],
)
def test_refusals_are_classified(
    exit_code: int, output_ok: bool, tail: str, expected: SliceError | None
) -> None:
    assert classify_result(exit_code, False, output_ok, tail) is expected


def test_reason_path_edge_cases() -> None:
    # Second review: a lone slash is not a path; single-quoted paths keep nothing of the path.
    assert engine_reason("width 0.4 / layer height") == "width 0.4 / layer height"
    assert engine_reason("cannot open '/x/a b.stl' now") == "cannot open <path> now"
