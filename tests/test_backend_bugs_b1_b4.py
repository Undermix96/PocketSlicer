"""Regressions for bugs B1-B4 found by an independent check of the design reference (2026-12-01).

All values are invented. D30 records the decisions behind B1 and B2.
"""

from __future__ import annotations

import pytest

from pocketslicer.domain.presets import (
    OverrideError,
    OverrideRejectedError,
    job_config,
    parse_bundle,
    render_ini,
    validate_overrides,
)
from pocketslicer.option_schema import load_schema
from pocketslicer.tools.option_schema_gen import strip_comments

SCHEMA = load_schema()
LEGACY_HOST_KEYS = ("octoprint_apikey", "octoprint_host", "octoprint_cafile")


def test_b1_legacy_print_host_keys_never_reach_a_job_config() -> None:
    text = (
        "[printer:Invented]\nnozzle_diameter = 0.4\noctoprint_apikey = INVENTED-KEY\n"
        "octoprint_host = invented.invalid\noctoprint_cafile = /x\n"
    )
    preset = parse_bundle(text, "invented.ini").presets[0]
    assert not set(LEGACY_HOST_KEYS) & preset.values.keys()
    rendered = render_ini(job_config(preset.values, {}))
    assert "INVENTED-KEY" not in rendered and "octoprint" not in rendered


@pytest.mark.parametrize("key", LEGACY_HOST_KEYS)
def test_b1_legacy_print_host_keys_are_refused_as_overrides(key: str) -> None:
    with pytest.raises(OverrideRejectedError) as err:
        validate_overrides({key: "x"}, {key}, SCHEMA)
    assert err.value.code is OverrideError.NOT_ALLOWED


@pytest.mark.parametrize("value", ["1", "15", "0.2", "0", "100"])
def test_b2_fill_density_override_needs_the_percent_sign(value: str) -> None:
    with pytest.raises(OverrideRejectedError) as err:
        validate_overrides({"fill_density": value}, {"fill_density"}, SCHEMA)
    assert err.value.code is OverrideError.INVALID_VALUE


@pytest.mark.parametrize("value", ["0%", "15%", "100%"])
def test_b2_fill_density_with_percent_is_accepted(value: str) -> None:
    assert validate_overrides({"fill_density": value}, {"fill_density"}, SCHEMA) == {
        "fill_density": value
    }


@pytest.mark.parametrize(
    "key", ["support_material_contact_distance", "support_material_bottom_contact_distance"]
)
def test_b3_commented_out_minimum_is_not_in_the_schema(key: str) -> None:
    assert validate_overrides({key: "-0.1"}, {key}, SCHEMA) == {key: "-0.1"}


def test_b4_commented_out_options_are_not_in_the_schema() -> None:
    assert "infill_only_where_needed" not in SCHEMA.options
    assert "pad_edge_radius" not in SCHEMA.options
    assert all("infill_only_where_needed" not in keys for keys in SCHEMA.preset_keys.values())
    with pytest.raises(OverrideRejectedError) as err:
        validate_overrides({"infill_only_where_needed": "1"}, {"infill_only_where_needed"}, SCHEMA)
    assert err.value.code is OverrideError.UNKNOWN_PARAMETER


def test_strip_comments_keeps_strings_and_lines() -> None:
    source = (
        'a = "http://x // y"; // gone\n'
        "//    def->min = 0;\n"
        "b = '/'; /* block\n spans */ c = 1;\n"
        'd = "esc \\" // still string"; e = 2; // gone too\n'
    )
    out = strip_comments(source)
    assert out.count("\n") == source.count("\n")
    assert '"http://x // y"' in out and "gone" not in out
    assert "def->min" not in out and "spans" not in out
    assert "c = 1;" in out and "b = '/';" in out
    assert '"esc \\" // still string"' in out and "e = 2;" in out


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("perimeter_acceleration", "25"),
        ("perimeter_acceleration", " 25"),
        ("infill_acceleration", "50"),
        ("skirt_height", "-1"),
    ],
)
def test_b5_values_the_engine_rewrites_are_refused(key: str, value: str) -> None:
    with pytest.raises(OverrideRejectedError) as err:
        validate_overrides({key: value}, {key}, SCHEMA)
    assert err.value.code is OverrideError.INVALID_VALUE


@pytest.mark.parametrize(
    ("key", "value"),
    [("perimeter_acceleration", "26"), ("infill_acceleration", "500"), ("skirt_height", "2")],
)
def test_b5_neighbouring_values_are_accepted(key: str, value: str) -> None:
    assert validate_overrides({key: value}, {key}, SCHEMA) == {key: value}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("support_material_pattern", "pillars"),
        ("draft_shield", "1"),
        ("gcode_label_objects", "1"),
        ("ensure_vertical_shell_thickness", "1"),
        ("gcode_flavor", "makerbot"),
        ("extrusion_width_ratio", "1.5"),
        ("first_layer_height_ratio", "1.5"),
        ("bed_size", "200,200"),
        ("randomize_start", "1"),
    ],
)
def test_b5_other_legacy_rewrites_are_already_refused(key: str, value: str) -> None:
    with pytest.raises(OverrideRejectedError):
        validate_overrides({key: value}, {key}, SCHEMA)
