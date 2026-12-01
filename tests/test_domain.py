"""Invariants of the pure domain rules."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import PurePosixPath as P

import pytest

from pocketslicer.domain.cli_args import build_slice_args, classify_result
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


def test_single_model_never_uses_merge() -> None:
    args = build_slice_args(P("p.ini"), [P("a.stl")], P("o.gcode"), P("d"))
    assert "--merge" not in args
    assert args[-1] == "a.stl"


def test_several_models_use_merge_with_arrange_flag() -> None:
    args = build_slice_args(P("p.ini"), [P("a.stl"), P("b.stl")], P("o.gcode"), P("d"))
    # R11: --merge alone crashes 2.9.7; it must always come with --no-dont-arrange.
    assert "--merge" in args and "--no-dont-arrange" in args
    assert args[-2:] == ["a.stl", "b.stl"]


@pytest.mark.parametrize("count", [1, 2, 5])
def test_merge_never_appears_without_arrange_flag(count: int) -> None:
    models = [P(f"m{i}.stl") for i in range(count)]
    args = build_slice_args(P("p.ini"), models, P("o.gcode"), P("d"), threads=4)
    assert ("--merge" in args) == ("--no-dont-arrange" in args)
    assert args[args.index("--output") + 1] == "o.gcode"
    assert args[args.index("--threads") + 1] == "4"
    assert args[args.index("--datadir") + 1] == "d"


def test_no_models_is_rejected() -> None:
    with pytest.raises(ValueError):
        build_slice_args(P("p.ini"), [], P("o.gcode"), P("d"))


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


def test_job_happy_path() -> None:
    job = _job()
    job.start()
    job.finish(NOW)
    assert job.state is JobState.DONE and job.is_final and job.finished_at == NOW


def test_job_failure_keeps_code() -> None:
    job = _job()
    job.fail(SliceError.ENGINE_CRASH, NOW)
    assert job.state is JobState.ERROR and job.error is SliceError.ENGINE_CRASH


@pytest.mark.parametrize("final", [JobState.DONE, JobState.ERROR])
def test_final_states_cannot_move(final: JobState) -> None:
    job = _job()
    job.start()
    if final is JobState.DONE:
        job.finish(NOW)
    else:
        job.fail(SliceError.NO_OUTPUT, NOW)
    with pytest.raises(InvalidTransitionError):
        job.start()


def test_queued_cannot_finish() -> None:
    with pytest.raises(InvalidTransitionError):
        _job().finish(NOW)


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
