"""The generated UI settings catalogue and labels (D46) against the CSV and the schema."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pocketslicer.domain.presets import DENIED_KEYS, FIXED_VALUES, is_denied
from pocketslicer.tools import settings_catalog_gen as gen

ROOT = Path(__file__).resolve().parent.parent
GENERATED = ROOT / "frontend" / "src" / "generated"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


CATALOG = load(GENERATED / "catalog.json")
EN = load(GENERATED / "settings.en.json")
IT = load(GENERATED / "settings.it.json")
SCHEMA = load(gen.SCHEMA_PATH)["options"]
ROWS = [r for r in gen.read_rows() if r["app"] == "yes"]
SETTINGS = CATALOG["settings"]


def placed() -> list[tuple[str, str, str, str]]:
    return [
        (tab["id"], page["id"], group["id"], key)
        for tab in CATALOG["tabs"]
        for page in tab["pages"]
        for group in page["groups"]
        for key in group["keys"]
    ]


def test_every_csv_row_is_placed_once_in_its_order() -> None:
    assert [key for *_, key in placed()] == [r["key"] for r in ROWS]
    assert [tab["id"] for tab in CATALOG["tabs"]] == ["print", "filament", "printer"]
    assert set(SETTINGS) == {r["key"] for r in ROWS}
    assert len(ROWS) == 335
    assert len(SETTINGS) == 333  # the compatibility lists appear in two tabs


def test_types_limits_and_choices_are_the_schema_ones() -> None:
    for key, entry in SETTINGS.items():
        option = SCHEMA[key]
        assert entry["type"] == option["type"], key
        assert entry.get("min") == option.get("min"), key
        assert entry.get("max") == option.get("max"), key
        assert entry.get("nullable", False) == option.get("nullable", False), key
        if option["type"] in ("enum", "enums"):
            assert entry["enum"] == option["enum"], key


def test_simple_mode_is_the_forty_simple_settings_and_the_support_style() -> None:
    simple = {k for k, v in SETTINGS.items() if v["mode"] == "simple"}
    assert simple == {r["key"] for r in ROWS if r["mode"] == "Simple"} | {"support_material_style"}
    assert len(simple) == 41


def test_blocked_settings_are_never_offered() -> None:
    assert not any(is_denied(k) or k in FIXED_VALUES for k in SETTINGS)
    assert not DENIED_KEYS & set(SETTINGS)
    assert not any(k.startswith("machine_") for k in SETTINGS)


def test_every_text_exists_in_both_languages() -> None:
    assert set(EN) == set(IT)
    assert all(EN.values()) and all(IT.values())
    expected = {f"label.{k}" for k in SETTINGS}
    for tab, page, group, _ in placed():
        expected |= {f"page.{tab}.{page}", f"group.{tab}.{page}.{group}"}
    for key, entry in SETTINGS.items():
        if "unit" in entry:
            expected.add(f"unit.{entry['unit']}")
        expected |= {f"enum.{key}.{value}" for value in entry.get("enum", [])}
    assert expected <= set(EN)
    assert set(EN) - expected == {"generated"}


def test_choice_labels_are_readable() -> None:
    assert EN["enum.brim_type.no_brim"] == "No brim"
    assert IT["enum.brim_type.no_brim"] == "Nessun brim"
    # Cloned from top_fill_pattern in the source.
    assert EN["enum.bottom_fill_pattern.monotoniclines"] == "Monotonic Lines"
    assert EN["label.top_solid_layers"] == "Solid layers: Top"


def test_custom_editors_are_marked() -> None:
    assert SETTINGS["start_gcode"]["multiline"] == "gcode"
    assert SETTINGS["end_filament_gcode"]["multiline"] == "gcode"
    assert SETTINGS["notes"]["multiline"] == "text"
    assert {k for k, v in SETTINGS.items() if v.get("raw")} == {
        "bed_shape",
        "compatible_printers",
        "compatible_prints",
        "filament_ramming_parameters",
        "gcode_substitutions",
    }


def test_parse_po_reads_multiline_entries_and_skips_contexts() -> None:
    po = 'msgid ""\nmsgstr "header"\n\nmsgid "a "\n"b"\nmsgstr "c "\n"d"\n\n'
    po += 'msgctxt "x"\nmsgid "e"\nmsgstr "f"\n\n#: ref\nmsgid "g\\n"\nmsgstr ""\n'
    assert gen.parse_po(po) == {"a b": "c d"}


@pytest.mark.parametrize(
    "block",
    [
        'def->set_enum<T>({ { "x", L("Ex") }, { "y", "Why" } });',
        'def->set_enum<T>(ConfigOptionEnum<T>::get_enum_names(), { L("Ex"), L("Why") });',
    ],
)
def test_enum_labels_reads_both_source_forms(block: str) -> None:
    source = (
        f'def = this->add("k", coEnum);\n// "x", L("no")\n{block}\ndef = this->add("l", coInt);'
    )
    assert gen.enum_labels(source, "k", ["x", "y"]) == {"x": "Ex", "y": "Why"}


def test_enum_labels_follows_a_clone_and_fails_loudly() -> None:
    source = (
        'auto def_a = def = this->add("a", coEnum);\ndef->set_enum<T>({ {"x", L("Ex")} });\n'
        'def = this->add("b", coEnum);\ndef->enum_def = f(def_a->enum_def->clone());\n'
    )
    assert gen.enum_labels(source, "b", ["x"]) == {"x": "Ex"}
    with pytest.raises(gen.CatalogError):
        gen.enum_labels(source, "a", ["x", "z"])
    with pytest.raises(gen.CatalogError):
        gen.enum_labels(source, "missing", ["x"])
