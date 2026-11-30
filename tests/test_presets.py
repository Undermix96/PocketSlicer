"""Invariants of presets, job config merge and override validation (D22-D24)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pocketslicer.domain.options import OptionSpec, valid_value
from pocketslicer.domain.presets import (
    MAX_OVERRIDES,
    OverrideError,
    OverrideRejectedError,
    PresetType,
    is_denied,
    merge,
    parse_bundle,
    preset_id,
    render_ini,
    validate_overrides,
)
from pocketslicer.option_schema import load_schema

FIXTURES = Path(__file__).resolve().parent.parent / "engine" / "test" / "fixtures"
BUNDLE = (FIXTURES / "bundle-invented.ini").read_text(encoding="utf-8")
SCHEMA = load_schema()

# The eight parameters the P4 UI offers, with valid values measured in the G-code (ENGINE.md §3.6).
P4_OVERRIDES = {
    "layer_height": "0.15",
    "fill_density": "35%",
    "fill_pattern": "gyroid",
    "perimeters": "4",
    "support_material": "1",
    "brim_width": "5",
    "temperature": "222",
    "bed_temperature": "66",
}


def _presets() -> dict[PresetType, dict[str, str]]:
    return {p.type: dict(p.values) for p in parse_bundle(BUNDLE, "bundle-invented.ini").presets}


def _available() -> set[str]:
    p = _presets()
    return set(merge(p[PresetType.PRINTER], p[PresetType.FILAMENT], p[PresetType.PRINT]))


# --- Bundle parsing ------------------------------------------------------------------------


def test_bundle_yields_one_preset_per_fff_section() -> None:
    bundle = parse_bundle(BUNDLE, "bundle-invented.ini")
    assert bundle.is_bundle
    assert sorted((p.type.value, p.name) for p in bundle.presets) == [
        ("filament", "Invented PLA"),
        ("print", "Invented 0.20mm"),
        ("printer", "Invented Printer 220"),
    ]


def test_sla_and_physical_printer_sections_are_ignored() -> None:
    bundle = parse_bundle(BUNDLE, "b.ini")
    for preset in bundle.presets:
        assert "printhost_password" not in preset.values
        assert "preset_name" not in preset.values


def test_denied_keys_never_survive_parsing() -> None:
    for preset in parse_bundle(BUNDLE, "b.ini").presets:
        assert not [k for k in preset.values if is_denied(k)]


def test_values_are_kept_exactly_as_written() -> None:
    expected = {}
    for line in BUNDLE.splitlines():
        if line.startswith("start_gcode = "):
            expected["start_gcode"] = line.split(" = ", 1)[1]
    printer = _presets()[PresetType.PRINTER]
    assert printer["start_gcode"] == expected["start_gcode"]
    assert "\\n" in printer["start_gcode"]  # escaped by PrusaSlicer, kept escaped


def test_single_file_profile_is_not_a_bundle() -> None:
    p2_profile = (FIXTURES / "printer-invented.ini").read_text(encoding="utf-8")
    bundle = parse_bundle(p2_profile, "printer-invented.ini")
    assert not bundle.is_bundle
    assert bundle.presets == ()


def test_crlf_comments_duplicates_and_odd_lines() -> None:
    text = (
        "# header\r\n; comment\r\n[print:A]\r\nlayer_height = 0.2\r\nBAD KEY = 1\r\n"
        "no equals sign\r\nstart_gcode = M117 a=b\r\n[print:A]\r\nlayer_height = 0.3\r\n"
    )
    (preset,) = parse_bundle(text, "f.ini").presets
    assert preset.values == {"layer_height": "0.3"}  # the later section wins
    (first,) = parse_bundle(text.split("[print:A]\r\nlayer_height = 0.3")[0], "f.ini").presets
    assert first.values == {"layer_height": "0.2", "start_gcode": "M117 a=b"}


def test_preset_ids_are_stable_and_distinct() -> None:
    a = preset_id("one.ini", PresetType.PRINT, "X")
    assert a == preset_id("one.ini", PresetType.PRINT, "X")
    others = {
        preset_id("two.ini", PresetType.PRINT, "X"),
        preset_id("one.ini", PresetType.FILAMENT, "X"),
        preset_id("one.ini", PresetType.PRINT, "Y"),
    }
    assert a not in others and len(others) == 3


# --- Merge ---------------------------------------------------------------------------------


def test_merge_order_later_layer_wins() -> None:
    merged = merge({"k": "printer", "a": "1"}, {"k": "filament"}, {"k": "print"}, {"k": "override"})
    assert merged == {"k": "override", "a": "1"}
    assert merge({"k": "printer"}, {"k": "filament"}, {})["k"] == "filament"


def test_merge_drops_denied_keys_from_every_layer() -> None:
    layers = [{"post_process": "x", "printhost_apikey": "y", "print_host": "z", "ok": "1"}] * 4
    assert merge(*layers) == {"ok": "1"}


# --- Overrides -----------------------------------------------------------------------------


def test_p4_overrides_are_accepted() -> None:
    assert validate_overrides(dict(P4_OVERRIDES), _available(), SCHEMA) == P4_OVERRIDES


def test_no_override_is_accepted() -> None:
    assert validate_overrides({}, _available(), SCHEMA) == {}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("temperature", "abc"),  # the engine turns this into 0 (ENGINE.md §3.6)
        ("fill_pattern", "nope"),  # the engine falls back to stars
        ("fill_pattern", "monotonic"),  # enum type value not allowed for this option
        ("support_material", "maybe"),
        ("support_material", "true"),
        ("fill_density", "150%"),
        ("perimeters", "-1"),
        ("perimeters", "4.5"),
        ("layer_height", "nan"),
        ("layer_height", "1e999"),
        ("layer_height", ""),
        ("temperature", "222,"),
        ("temperature", "nil"),  # not nullable
        ("layer_height", "0.2\npost_process = /bin/sh"),
        ("layer_height", "0.2\r"),
        ("start_gcode", "G28\nM104 S0"),
        ("start_gcode", "x" * 70000),
    ],
)
def test_invalid_values_are_refused(key: str, value: str) -> None:
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides({key: value}, _available(), SCHEMA)
    assert exc.value.code is OverrideError.INVALID_VALUE
    assert exc.value.key == key


@pytest.mark.parametrize("key", ["post_process", "host_type", "print_host", "printhost_apikey"])
def test_denied_keys_are_refused_even_if_available(key: str) -> None:
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides({key: "x"}, _available() | {key}, SCHEMA)
    assert exc.value.code is OverrideError.NOT_ALLOWED


@pytest.mark.parametrize("key", ["foo_unknown_key", "exposure_time"])
def test_keys_outside_the_presets_are_refused(key: str) -> None:
    # exposure_time exists in the schema (SLA) but not in FFF presets.
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides({key: "1"}, _available(), SCHEMA)
    assert exc.value.code is OverrideError.UNKNOWN_PARAMETER


def test_key_in_presets_but_not_in_schema_is_refused() -> None:
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides({"made_up": "1"}, {"made_up"}, SCHEMA)
    assert exc.value.code is OverrideError.UNKNOWN_PARAMETER


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        "layer_height=0.2",
        {"layer_height": 0.2},
        {"support_material": True},
        {"layer_height": None},
        {str(i): "1" for i in range(MAX_OVERRIDES + 1)},
    ],
)
def test_malformed_overrides_are_refused(raw: object) -> None:
    with pytest.raises(OverrideRejectedError) as exc:
        validate_overrides(raw, _available(), SCHEMA)
    assert exc.value.code is OverrideError.INVALID


def test_every_preset_value_of_the_fixture_is_valid() -> None:
    # No false refusals: values written by PrusaSlicer itself always pass (D24).
    for preset in parse_bundle(BUNDLE, "b.ini").presets:
        for key, value in preset.values.items():
            assert key in SCHEMA.preset_keys[preset.type.value], key
            assert valid_value(SCHEMA.options[key], value), key


# --- Value checks --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "good", "bad"),
    [
        (OptionSpec("bools"), ["0", "1,0", "1, 1"], ["2", "1,,0", ""]),
        (OptionSpec("floats", nullable=True), ["nil", "1.5,nil", "-2"], ["a", "nil,x"]),
        (OptionSpec("percent", min=0, max=100), ["20", "20%", "0.5%"], ["101%", "20%%", "-1"]),
        (OptionSpec("float_or_percent"), ["0.4", "85%"], ["mm", "%"]),
        (OptionSpec("points"), ["0x0,220x0,220x220"], ["0x0,", "0,0", "1x"]),
        (OptionSpec("enum", enum=frozenset({"a"})), ["a"], ["b", "A"]),
        (OptionSpec("enum"), ["anything_open-1"], ["two words", ""]),
        # TAB is written as is by PrusaSlicer; line separators of any kind are refused.
        (
            OptionSpec("string"),
            ["", '"quoted"', "M104 S200\\nG28", "a\tb"],
            ["a\nb", "a" + chr(0x2028) + "b"],
        ),
    ],
)
def test_value_forms(spec: OptionSpec, good: list[str], bad: list[str]) -> None:
    assert all(valid_value(spec, v) for v in good), good
    assert not any(valid_value(spec, v) for v in bad), bad


# --- Job config file -----------------------------------------------------------------------


def test_render_ini_round_trips_through_the_parser() -> None:
    p = _presets()
    config = merge(p[PresetType.PRINTER], p[PresetType.FILAMENT], p[PresetType.PRINT], P4_OVERRIDES)
    text = render_ini(config)
    (preset,) = parse_bundle("[print:job]\n" + text, "job").presets
    assert dict(preset.values) == config
    for key, value in P4_OVERRIDES.items():
        assert f"\n{key} = {value}\n" in text


@pytest.mark.parametrize(
    "config",
    [{"a": "1\nb = 2"}, {"post_process": "x"}, {"Bad Key": "1"}, {"a": "\x00"}],
)
def test_render_ini_refuses_unsafe_lines(config: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        render_ini(config)
