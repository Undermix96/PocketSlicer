"""Independent verification of presets, overrides and the option schema (D22-D24).

Edge cases and invariants written by a verifier that did not see how the code was written.
Engine facts used below were measured on pocketslicer-engine:2.9.7-test (2026-11-30):
- PrusaSlicer saves a literal TAB inside string values (`--save` keeps `G28<TAB>X0`).
- A Unicode digit such as `\u0662\u0660\u0660` in `temperature` is read as 0 with exit 0.
- The engine's .ini reader splits lines on LF only: U+2028 inside a value stays in that value.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from pocketslicer.domain.options import MAX_VALUE_LENGTH, OptionSpec, is_single_line, valid_value
from pocketslicer.domain.presets import (
    OverrideError,
    OverrideRejectedError,
    PresetType,
    merge,
    parse_bundle,
    preset_id,
    render_ini,
    validate_overrides,
)
from pocketslicer.option_schema import load_schema

SCHEMA = load_schema()
ROOT = Path(__file__).resolve().parent.parent
SCHEMA_JSON = json.loads(
    (ROOT / "src" / "pocketslicer" / "data" / "option_schema.json").read_text("utf-8")
)
ALL_PRESET_KEYS = frozenset().union(*SCHEMA.preset_keys.values())


# --- Bundle parsing ------------------------------------------------------------------------


def test_bom_before_first_section_is_ignored() -> None:
    bundle = parse_bundle("﻿[print:A]\nlayer_height = 0.2\n", "b.ini")
    assert bundle.is_bundle
    assert [p.name for p in bundle.presets] == ["A"]


def test_whitespace_around_header_key_and_equals() -> None:
    text = "  [print:A]  \n  layer_height   =   0.2  \nempty =\nk = a = b\n"
    (preset,) = parse_bundle(text, "b.ini").presets
    assert dict(preset.values) == {"layer_height": "0.2", "empty": "", "k": "a = b"}


def test_section_name_with_colon_and_bracket_and_unicode() -> None:
    text = "[print:My: fancy] preset è 🙂]\nlayer_height = 0.2\n"
    (preset,) = parse_bundle(text, "b.ini").presets
    assert preset.name == "My: fancy] preset è 🙂"
    assert preset.type is PresetType.PRINT


def test_sla_only_file_is_not_a_bundle() -> None:
    text = "[sla_print:A]\nlayer_height = 0.05\n[presets]\nprint = A\n[physical_printer:P]\nx = 1\n"
    bundle = parse_bundle(text, "b.ini")
    assert not bundle.is_bundle
    assert bundle.presets == ()


@pytest.mark.parametrize(
    "key",
    [
        "post_process",
        "host_type",
        "print_host",
        "printhost_apikey",
        "printhost_cafile",
        "printhost_x",
    ],
)
def test_denied_keys_dropped_in_every_section_and_position(key: str) -> None:
    text = (
        f"[printer:P]\n{key} = secret\n  {key}=secret2\n"
        f"[filament:F]\n{key} = s\n[print:X]\n{key}=s\n"
    )
    for preset in parse_bundle(text, "b.ini").presets:
        assert key not in preset.values


def test_uppercase_or_prefixless_variants_never_reach_a_job_config() -> None:
    text = "[print:X]\nPRINTHOST_APIKEY = s\nPost_Process = s\nprinthost = s\n"
    (preset,) = parse_bundle(text, "b.ini").presets
    assert "PRINTHOST_APIKEY" not in preset.values
    assert "Post_Process" not in preset.values
    # Not denied (no underscore), but also not an option: always refused when overridden. Keys
    # that are not PrusaSlicer keys at all get invalid_overrides without being echoed (review 3).
    for key in ("PRINTHOST_APIKEY", "printhost", "POST_PROCESS", "print_host "):
        with pytest.raises(OverrideRejectedError) as exc:
            validate_overrides({key: "x"}, {key}, SCHEMA)
        assert exc.value.code in (
            OverrideError.UNKNOWN_PARAMETER,
            OverrideError.NOT_ALLOWED,
            OverrideError.INVALID,
        )


def test_unicode_line_separator_in_a_value_does_not_inject_a_key() -> None:
    # The engine reads `notes = hi<U+2028>layer_height = 9` as one line (only LF splits), so
    # the parser must not produce a `layer_height` that PrusaSlicer would never see.
    for sep in ("\u2028", "\u2029", "\x85"):
        text = f"[print:A]\nnotes = hi{sep}layer_height = 9\n"
        (preset,) = parse_bundle(text, "b.ini").presets
        assert "layer_height" not in preset.values, repr(sep)


def test_huge_bundle_parses() -> None:
    lines = ["[print:A]"] + [f"k{i} = {i}" for i in range(200_000)]
    (preset,) = parse_bundle("\n".join(lines), "b.ini").presets
    assert len(preset.values) == 200_000


def test_preset_ids_depend_on_every_part() -> None:
    a = preset_id("f.ini", PresetType.PRINT, "x")
    assert a == preset_id("f.ini", PresetType.PRINT, "x")
    assert (
        len(
            {
                a,
                preset_id("g.ini", PresetType.PRINT, "x"),
                preset_id("f.ini", PresetType.FILAMENT, "x"),
                preset_id("f.ini", PresetType.PRINT, "y"),
            }
        )
        == 4
    )


def test_merge_keeps_later_layer_and_never_returns_denied() -> None:
    out = merge(
        {"a": "1", "post_process": "x"}, {"a": "2"}, {"b": "3"}, {"a": "4", "printhost_x": "y"}
    )
    assert out == {"a": "4", "b": "3"}


# --- Override validation -------------------------------------------------------------------


def _check(key: str, value: str) -> bool:
    return valid_value(SCHEMA.options[key], value)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("layer_height", "+0.2"),
        ("layer_height", ".2"),
        ("layer_height", "2."),
        ("layer_height", "2e-1"),
        ("fill_density", "15"),
        ("fill_density", "100%"),
        ("fill_density", "0"),
        ("perimeters", "+3"),
        ("perimeters", "-0"),
        ("perimeters", "10000"),
        ("brim_width", "200"),
        ("temperature", "1500"),
        ("temperature", "200, 210"),
        ("bed_temperature", "300"),
        ("first_layer_height", "75%"),
        ("bed_shape", "-10x-10,210x-10,210x210"),
        ("bed_shape", "0x0, 200x0, 200x200"),
        ("filament_retract_length", "nil,1.5"),
        ("idle_temperature", "nil, nil"),
    ],
)
def test_valid_forms_are_accepted(key: str, value: str) -> None:
    assert _check(key, value)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("layer_height", " 0.2"),
        ("layer_height", "0.2 "),
        ("layer_height", "0x10"),
        ("layer_height", "-0.1"),
        ("layer_height", "inf"),
        ("layer_height", "nan"),
        ("layer_height", "1e400"),
        ("layer_height", "1_0"),
        ("layer_height", "nil"),
        ("layer_height", ""),
        ("layer_height", "0,2"),
        ("fill_density", "101"),
        ("fill_density", "15 %"),
        ("perimeters", "3.0"),
        ("perimeters", "10001"),
        ("perimeters", "1e2"),
        ("support_material", "true"),
        ("support_material", " 1"),
        ("brim_width", "200.0001"),
        ("temperature", "1501"),
        ("temperature", "200,"),
        ("temperature", ",200"),
        ("temperature", "nil"),
        ("temperature", "200;210"),
        ("bed_temperature", "-1"),
        ("fill_pattern", "Gyroid"),
        ("fill_pattern", "monotonic"),
        ("fill_pattern", " gyroid"),
        ("filament_retract_length", "nil x"),
    ],
)
def test_invalid_forms_are_refused(key: str, value: str) -> None:
    assert not _check(key, value)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        # Unicode decimal digits: Python's \d and float() accept them, the engine reads 0
        # (measured: `temperature = \u0662\u0660\u0660` slices with temperature 0, exit 0).
        ("temperature", "\u0662\u0660\u0660"),
        ("temperature", "\uff12\uff10\uff10"),
        ("bed_temperature", "\u0666\u0660"),
        ("layer_height", "\u0660.\u0662"),
        ("perimeters", "\u0663"),
        ("fill_density", "\u0662\u0660%"),
        ("bed_shape", "\u0660x\u0660"),
    ],
)
def test_non_ascii_digits_are_refused(key: str, value: str) -> None:
    assert not _check(key, value)


def test_every_number_accepted_is_finite_and_in_range() -> None:
    samples = ["0", "1", "-1", "1e308", "1e-400", "9" * 400, "0." + "0" * 400 + "1", "+.5", "5."]
    for key in ALL_PRESET_KEYS:
        spec = SCHEMA.options[key]
        if spec.type not in ("float", "int", "percent", "float_or_percent"):
            continue
        for s in samples:
            if valid_value(spec, s):
                n = float(s)
                assert math.isfinite(n)
                assert spec.min is None or n >= spec.min
                assert spec.max is None or n <= spec.max


def test_ints_are_limited_to_what_the_engine_can_read() -> None:
    # The engine refuses `skirts = 99999999999` (exit 1, "Invalid value"): it should be
    # invalid_parameter_value, not a failed slice.
    assert not _check("skirts", "99999999999")


def test_tab_in_a_string_value_is_accepted() -> None:
    # PrusaSlicer writes TAB unescaped in custom G-code (measured with --save), so a value it
    # wrote must not be refused (D24) and must render.
    assert _check("start_gcode", "G28\tX0")
    assert "start_gcode = G28\tX0\n" in render_ini({"start_gcode": "G28\tX0"})


def test_preset_value_with_tab_does_not_break_the_job_config() -> None:
    text = "[printer:P]\nstart_gcode = G28\tX0\n[filament:F]\n[print:X]\n"
    p = {pr.type: dict(pr.values) for pr in parse_bundle(text, "b.ini").presets}
    render_ini(merge(p[PresetType.PRINTER], p[PresetType.FILAMENT], p[PresetType.PRINT]))


@pytest.mark.parametrize("ch", ["\n", "\r", "\x00", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e"])
def test_control_line_breaks_are_never_single_line(ch: str) -> None:
    assert not is_single_line(f"a{ch}b")
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides({"start_gcode": f"G28{ch}post_process = x"}, {"start_gcode"}, SCHEMA)
    assert exc.value.code is OverrideError.INVALID_VALUE


@pytest.mark.parametrize("sep", ["\u2028", "\u2029", "\x85"])
def test_rendered_ini_has_one_python_line_per_key(sep: str) -> None:
    # "The rendered job .ini can never contain an injected line": the app's own parser splits
    # on these separators, so render_ini must refuse them (or the parser must not split).
    try:
        text = render_ini({"start_gcode": f"G28{sep}temperature = 0"})
    except ValueError:
        return
    (preset,) = parse_bundle("[print:job]\n" + text, "job").presets
    assert "temperature" not in preset.values


def test_length_cap_is_inclusive() -> None:
    spec = OptionSpec("string")
    assert valid_value(spec, "a" * MAX_VALUE_LENGTH)
    assert not valid_value(spec, "a" * (MAX_VALUE_LENGTH + 1))


def test_long_numeric_strings_do_not_hang() -> None:
    assert not _check("layer_height", "1" * MAX_VALUE_LENGTH + "x")
    assert not _check("temperature", ",".join(["200"] * 20000) + ",x")


def test_nil_refused_for_every_non_nullable_vector() -> None:
    for key in ALL_PRESET_KEYS:
        spec = SCHEMA.options[key]
        if spec.is_vector and not spec.nullable:
            assert not valid_value(spec, "nil"), key


def test_denied_override_refused_even_when_value_invalid() -> None:
    for key in ("post_process", "printhost_apikey", "host_type", "print_host"):
        with pytest.raises(OverrideRejectedError) as exc:
            validate_overrides({key: "a\nb"}, ALL_PRESET_KEYS | {key}, SCHEMA)
        assert exc.value.code is OverrideError.NOT_ALLOWED
        assert exc.value.key == key


def test_accepted_override_renders_as_exactly_one_line() -> None:
    values = ["0.2", "G28 ; home", '"a";"b"', "x = y", "[print:evil]", "#comment", "é 🙂"]
    for value in values:
        out = validate_overrides({"start_gcode": value}, {"start_gcode"}, SCHEMA)
        text = render_ini(out)
        assert text.count("\n") == 2
        assert text.endswith(f"start_gcode = {value}\n")


# --- Schema against PrusaSlicer 2.9.7 source (checked by hand, 2026-11-30) -----------------


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("layer_height", {"type": "float", "min": 0.0}),
        ("fill_density", {"type": "percent", "min": 0.0, "max": 100.0}),
        ("perimeters", {"type": "int", "min": 0.0, "max": 10000.0}),
        ("support_material", {"type": "bool"}),
        ("brim_width", {"type": "float", "min": 0.0, "max": 200.0}),
        ("temperature", {"type": "ints", "min": 0.0, "max": 1500.0}),
        ("bed_temperature", {"type": "ints", "min": 0.0, "max": 300.0}),
        ("extrusion_multiplier", {"type": "floats", "max": 2.0}),
        ("filament_retract_length", {"type": "floats", "nullable": True}),
        ("idle_temperature", {"type": "ints", "nullable": True, "min": 0.0, "max": 1500.0}),
        ("first_layer_height", {"type": "float_or_percent", "min": 0.0}),
        ("bed_shape", {"type": "points"}),
    ],
)
def test_schema_matches_source(key: str, expected: dict[str, object]) -> None:
    got = {k: v for k, v in SCHEMA_JSON["options"][key].items() if k != "category"}
    assert got == expected


def test_closed_enum_values_are_values_not_labels() -> None:
    # set_enum<T>(ConfigOptionEnum<T>::get_enum_names(), {labels}) must yield the key names
    # (e.g. zigzag/cross/dynamic), not the labels.
    for key, spec in SCHEMA_JSON["options"].items():
        for value in spec.get("enum", []):
            if key not in ("printer_technology", "thumbnails_format"):
                assert value == value.lower() and " " not in value, (key, value)
