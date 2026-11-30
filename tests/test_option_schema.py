"""The schema generator (on invented C++ snippets) and the committed schema (D24)."""

from __future__ import annotations

import pytest

from pocketslicer.domain.presets import PresetType
from pocketslicer.option_schema import load_schema
from pocketslicer.tools.option_schema_gen import SchemaError, build_schema, parse_options

# Invented snippet shaped like PrusaSlicer's PrintConfig.cpp (each form the generator handles).
CONFIG_CPP = """
static void unrelated() {}
PrintConfigDef::PrintConfigDef()
{
    init_common_params();
}

void PrintConfigDef::init_common_params()
{
    ConfigOptionDef* def;
    const int max_temp = 1500;
    def = this->add("printer_technology", coEnum);
    def->set_enum<PrinterTechnology>({ "FFF", "SLA" });

    def = this->add("temperature", coInts);
    def->label = L("Other layers (not copied)");
    def->min = 0;
    def->max = max_temp;

    auto def_top = def = this->add("top_fill_pattern", coEnum);
    def->category = L("Infill");
    def->set_enum<InfillPattern>({
        { "rectilinear", L("Rectilinear") },
        { "monotonic",   L("Monotonic") }
    });

    def = this->add("bottom_fill_pattern", coEnum);
    def->enum_def = Slic3r::clonable_ptr<Slic3r::ConfigOptionEnumDef>(def_top->enum_def->clone());

    def = this->add("fill_density", coPercent);
    def->min = 0;
    def->max = 100;
    def->set_enum_values(ConfigOptionDef::GUIType::f_enum_open, { { "0", "0%" } });

    def = this->add("retract_length", coFloats);
    def->min = 0.5f;

    for (const char *opt_key : { "retract_length" }) {
        auto it_opt = options.find(opt_key);
        def = this->add_nullable(std::string("filament_") + opt_key, it_opt->second.type);
        def->min  = it_opt->second.min;
    }

    std::vector<AxisDefault> axes {
        { "x", { 500., 200. } },
        { "e", { 120., 120. } }
    };
    for (const AxisDefault &axis : axes) {
        def = this->add("machine_max_feedrate_" + axis.name, coFloats);
    }

    def = this->add("tilt_speed", coEnums);
    def->set_enum<TiltSpeeds>(tilt_il);

    def = this->add("printer-profile", coString);
    init_sla_support_params("");
    init_sla_support_params("branching");
}

void PrintConfigDef::init_sla_support_params(const std::string &prefix)
{
    def = this->add(prefix + "support_head_width", coFloat);
    def->min = -max_temp;
}

const std::initializer_list<std::pair<std::string_view, std::string_view>> tilt_il = {
    { "move120", "120" }, { "layer200", "200" }
};

void PrintConfigDef::handle_legacy(t_config_option_key &opt_key, std::string &value)
{
    def = this->add("legacy_should_not_appear", coBool);
}

CLIActionsConfigDef::CLIActionsConfigDef()
{
    def = this->add("export_gcode", coBool);
}
"""

PRESET_CPP = """
static std::vector<std::string> s_Preset_print_options {
    "fill_density", "top_fill_pattern", "bottom_fill_pattern" };
static std::vector<std::string> s_Preset_filament_options {
    "temperature", "filament_retract_length" };
static std::vector<std::string> s_Preset_machine_limits_options {
    "machine_max_feedrate_x", "machine_max_feedrate_e" };
static std::vector<std::string> s_Preset_printer_options {
    "printer_technology" };
"""
EXTRUDER_KEYS = '\n    m_extruder_option_keys = { "retract_length" };\n'
SETTINGS_IDS = "".join(
    f'    def = this->add("{k}", coString);\n'
    for k in ("print_settings_id", "filament_settings_id", "printer_settings_id")
)


def _full_source() -> str:
    return (
        CONFIG_CPP.replace(
            '    init_sla_support_params("");', SETTINGS_IDS + '    init_sla_support_params("");'
        )
        + EXTRUDER_KEYS
    )


def test_generator_handles_every_definition_form() -> None:
    options = parse_options(CONFIG_CPP)
    assert options["printer_technology"].enum == ["FFF", "SLA"]
    assert (options["temperature"].min, options["temperature"].max) == (0, 1500)
    assert options["top_fill_pattern"].enum == ["rectilinear", "monotonic"]
    assert options["bottom_fill_pattern"].enum == ["rectilinear", "monotonic"]
    assert options["fill_density"].enum_open
    assert "enum" not in options["fill_density"].to_json()
    assert options["filament_retract_length"].nullable
    assert options["filament_retract_length"].type == "floats"
    assert options["filament_retract_length"].min == 0.5
    assert {"machine_max_feedrate_x", "machine_max_feedrate_e"} <= options.keys()
    assert options["tilt_speed"].enum == ["move120", "layer200"]
    assert {"support_head_width", "branchingsupport_head_width"} <= options.keys()
    assert options["support_head_width"].min == -1500
    assert options["top_fill_pattern"].category == "Infill"
    assert "label" not in options["temperature"].to_json()  # display text is not copied (D18)
    for absent in ("printer-profile", "legacy_should_not_appear", "export_gcode"):
        assert absent not in options


def test_generator_records_preset_keys_and_source() -> None:
    schema = build_schema(_full_source(), PRESET_CPP, "version_x")
    assert schema["source"]["tag"] == "version_x"
    assert "retract_length" in schema["preset_keys"]["printer"]
    assert "printer_settings_id" in schema["preset_keys"]["printer"]


def test_generator_fails_on_preset_key_without_definition() -> None:
    preset = PRESET_CPP.replace('"temperature",', '"temperature", "undefined_key",')
    with pytest.raises(SchemaError, match="undefined_key"):
        build_schema(_full_source(), preset, "t")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("def->max = max_temp;", "def->max = SOME_NEW_CONSTANT;", "limit"),
        ("const int max_temp = 1500;", "const int max_temp = 900;", "max_temp"),
        ('this->add("temperature", coInts)', 'this->add("temperature", coNewType)', "type"),
        ('{ "FFF", "SLA" }', "{ }", "enum"),
    ],
)
def test_generator_fails_loudly_on_unexpected_source(old: str, new: str, message: str) -> None:
    assert old in CONFIG_CPP
    with pytest.raises(SchemaError, match=message):
        parse_options(CONFIG_CPP.replace(old, new))


# --- Committed schema ----------------------------------------------------------------------


def test_committed_schema_covers_every_preset_key() -> None:
    schema = load_schema()
    assert set(schema.preset_keys) == {t.value for t in PresetType}
    for keys in schema.preset_keys.values():
        assert keys <= schema.options.keys()


def test_committed_schema_p4_parameters() -> None:
    o = load_schema().options
    assert o["fill_pattern"].type == "enum"
    assert o["fill_pattern"].enum is not None and len(o["fill_pattern"].enum) == 18
    assert "monotonic" not in o["fill_pattern"].enum  # refused by the CLI (ENGINE.md §3.6)
    assert (o["fill_density"].type, o["fill_density"].max) == ("percent", 100)
    assert o["temperature"].type == "ints"
    assert o["bed_temperature"].type == "ints"
    assert o["support_material"].type == "bool"
    assert o["perimeters"].type == "int"
    assert o["layer_height"].type == "float"
    assert o["brim_width"].type == "float"
