// One case per row of docs/design/claude-design-brief.md §3 (R18).
import { describe, expect, test } from "vitest";
import { SETTINGS } from "./catalog.ts";
import { Config, type Values } from "./config.ts";
import { answer, changePresets, createEditor, type Editor, edit, reset } from "./editor.ts";
import { disabledReason, RULED_KEYS } from "./rules.ts";

type Row = [keys: string, enabled: Values, disabled: Values];

const supports = { support_material: "1", raft_layers: "0" };
const noSupports = { support_material: "0", raft_layers: "0" };

const ROWS: Row[] = [
  [
    "extra_perimeters overhangs seam_position gap_fill_speed",
    { perimeters: "1" },
    { perimeters: "0" },
  ],
  [
    "thin_walls",
    { perimeter_generator: "classic", perimeters: "0" },
    { perimeter_generator: "arachne" },
  ],
  [
    "overhang_speed_0 overhang_speed_3",
    { enable_dynamic_overhang_speeds: "1" },
    { enable_dynamic_overhang_speeds: "0" },
  ],
  [
    "top_solid_min_thickness",
    { spiral_vase: "0", top_solid_layers: "3", ensure_vertical_shell_thickness: "enabled" },
    { spiral_vase: "0", top_solid_layers: "3", ensure_vertical_shell_thickness: "disabled" },
  ],
  [
    "bottom_solid_min_thickness",
    { spiral_vase: "0", bottom_solid_layers: "3", ensure_vertical_shell_thickness: "partial" },
    { spiral_vase: "1", bottom_solid_layers: "3", ensure_vertical_shell_thickness: "partial" },
  ],
  ["scarf_seam_placement", { spiral_vase: "0" }, { spiral_vase: "1" }],
  [
    "scarf_seam_length",
    { spiral_vase: "0", scarf_seam_placement: "contours" },
    { spiral_vase: "0", scarf_seam_placement: "nowhere" },
  ],
  [
    "avoid_crossing_curled_overhangs",
    { avoid_crossing_perimeters: "0" },
    { avoid_crossing_perimeters: "1" },
  ],
  [
    "avoid_crossing_perimeters",
    { avoid_crossing_curled_overhangs: "0" },
    { avoid_crossing_curled_overhangs: "1" },
  ],
  [
    "avoid_crossing_perimeters_max_detour",
    { avoid_crossing_perimeters: "1" },
    { avoid_crossing_perimeters: "0" },
  ],
  [
    "wall_transition_angle min_bead_width",
    { perimeter_generator: "arachne" },
    { perimeter_generator: "classic" },
  ],
  [
    "fill_pattern infill_anchor_max automatic_infill_combination",
    { fill_density: "15%" },
    { fill_density: "0%" },
  ],
  [
    "infill_every_layers",
    { fill_density: "15%", automatic_infill_combination: "0" },
    { fill_density: "15%", automatic_infill_combination: "1" },
  ],
  [
    "automatic_infill_combination_max_layer_height",
    { fill_density: "15%", automatic_infill_combination: "1" },
    { fill_density: "15%", automatic_infill_combination: "0" },
  ],
  [
    "infill_anchor",
    { fill_density: "15%", infill_anchor_max: "50" },
    { fill_density: "15%", infill_anchor_max: "0" },
  ],
  [
    "top_fill_pattern infill_first solid_infill_speed",
    { top_solid_layers: "0", bottom_solid_layers: "1" },
    { top_solid_layers: "0", bottom_solid_layers: "0" },
  ],
  [
    "fill_angle bridge_speed",
    { fill_density: "0%", top_solid_layers: "1", bottom_solid_layers: "0" },
    { fill_density: "0%", top_solid_layers: "0", bottom_solid_layers: "0" },
  ],
  [
    "top_solid_infill_speed",
    { top_solid_layers: "0", spiral_vase: "1", bottom_solid_layers: "2" },
    { top_solid_layers: "0", spiral_vase: "0", bottom_solid_layers: "2" },
  ],
  ["ironing_type ironing_speed", { ironing: "1" }, { ironing: "0" }],
  [
    "perimeter_acceleration wipe_tower_acceleration",
    { default_acceleration: "1000" },
    { default_acceleration: "0" },
  ],
  [
    "skirt_height",
    { skirts: "1", draft_shield: "disabled" },
    { skirts: "1", draft_shield: "enabled" },
  ],
  ["skirt_distance draft_shield min_skirt_length", { skirts: "1" }, { skirts: "0" }],
  ["brim_width brim_separation", { brim_type: "outer_only" }, { brim_type: "no_brim" }],
  [
    "perimeter_extruder",
    { perimeters: "0", brim_type: "outer_only" },
    { perimeters: "0", brim_type: "no_brim" },
  ],
  [
    "perimeter_extrusion_width",
    { perimeters: "0", skirts: "1", brim_type: "no_brim" },
    { perimeters: "0", skirts: "0", brim_type: "no_brim" },
  ],
  ["support_material_extruder", { ...noSupports, skirts: "1" }, { ...noSupports, skirts: "0" }],
  [
    "support_material_speed",
    { ...noSupports, brim_type: "outer_only", skirts: "0" },
    { ...noSupports, brim_type: "no_brim", skirts: "0" },
  ],
  ["support_material_style support_material_spacing dont_support_bridges", supports, noSupports],
  ["support_material_contact_distance", { support_material: "0", raft_layers: "2" }, noSupports],
  [
    "support_material_threshold",
    { ...supports, support_material_auto: "1" },
    { ...supports, support_material_auto: "0" },
  ],
  [
    "support_material_bottom_contact_distance",
    { ...supports, support_material_contact_distance: "0.2" },
    { ...supports, support_material_contact_distance: "0" },
  ],
  [
    "support_material_closing_radius",
    { ...supports, support_material_style: "snug" },
    { ...supports, support_material_style: "grid" },
  ],
  [
    "support_material_synchronize_layers",
    { ...supports, support_material_contact_distance: "0" },
    { ...supports, support_material_contact_distance: "0.2" },
  ],
  [
    "support_material_interface_speed",
    { ...supports, support_material_interface_layers: "2" },
    { ...supports, support_material_interface_layers: "0" },
  ],
  [
    "support_tree_angle",
    {
      support_material_style: "organic",
      support_material: "0",
      support_material_enforce_layers: "3",
    },
    {
      support_material_style: "organic",
      support_material: "0",
      support_material_enforce_layers: "0",
    },
  ],
  [
    "raft_contact_distance",
    { raft_layers: "2", support_material_contact_distance: "0.2" },
    { raft_layers: "2", support_material_contact_distance: "0" },
  ],
  ["raft_expansion first_layer_speed_over_raft", { raft_layers: "1" }, { raft_layers: "0" }],
  ["standby_temperature_delta", { ooze_prevention: "1" }, { ooze_prevention: "0" }],
  [
    "wipe_tower_width single_extruder_multi_material_priming",
    { wipe_tower: "1" },
    { wipe_tower: "0" },
  ],
  ["interlocking_depth", { interlocking_beam: "1" }, { interlocking_beam: "0" }],
  ["mmu_segmented_region_max_width", { interlocking_beam: "0" }, { interlocking_beam: "1" }],
  [
    "mmu_segmented_region_interlocking_depth",
    { interlocking_beam: "0", mmu_segmented_region_max_width: "1" },
    { interlocking_beam: "0", mmu_segmented_region_max_width: "0" },
  ],
  [
    "compatible_printers_condition",
    { compatible_printers: "" },
    { compatible_printers: '"Printer A"' },
  ],
  ["compatible_prints_condition", { compatible_prints: '""' }, { compatible_prints: "x" }],
  ["max_fan_speed cooling_slowdown_logic", { cooling: "1" }, { cooling: "0" }],
  [
    "min_fan_speed full_fan_speed_layer",
    { cooling: "0", fan_always_on: "1" },
    { cooling: "0", fan_always_on: "0" },
  ],
  ["overhang_fan_speed_2", { enable_dynamic_fan_speeds: "1" }, { enable_dynamic_fan_speeds: "0" }],
  [
    "cooling_perimeter_transition_distance",
    { cooling: "1", cooling_slowdown_logic: "consistent_surface" },
    { cooling: "1", cooling_slowdown_logic: "uniform_cooling" },
  ],
  [
    "filament_multitool_ramming_flow",
    { filament_multitool_ramming: "1" },
    { filament_multitool_ramming: "0" },
  ],
  [
    "filament_retract_speed filament_wipe",
    { filament_retract_length: "nil" },
    { filament_retract_length: "0" },
  ],
  [
    "filament_retract_lift",
    { filament_travel_ramping_lift: "nil" },
    { filament_travel_ramping_lift: "1" },
  ],
  [
    "filament_travel_slope",
    { filament_travel_ramping_lift: "nil" },
    { filament_travel_ramping_lift: "0" },
  ],
  [
    "filament_retract_lift_above",
    { filament_travel_max_lift: "0", filament_retract_lift: "nil" },
    { filament_travel_max_lift: "0", filament_retract_lift: "0" },
  ],
  [
    "single_extruder_multi_material toolchange_gcode retract_length_toolchange",
    { nozzle_diameter: "0.4,0.4" },
    { nozzle_diameter: "0.4" },
  ],
  ["silent_mode", { gcode_flavor: "marlin2" }, { gcode_flavor: "klipper" }],
  ["retract_length", { use_firmware_retraction: "0" }, { use_firmware_retraction: "1" }],
  ["retract_lift", { travel_ramping_lift: "0" }, { travel_ramping_lift: "1" }],
  ["travel_slope", { travel_ramping_lift: "1" }, { travel_ramping_lift: "0" }],
  [
    "retract_before_travel",
    { retract_length: "0", use_firmware_retraction: "1" },
    { retract_length: "0", use_firmware_retraction: "0" },
  ],
  [
    "retract_lift_above",
    { travel_ramping_lift: "1", travel_max_lift: "0.6", retract_lift: "0" },
    { travel_ramping_lift: "0", travel_max_lift: "0.6", retract_lift: "0" },
  ],
  [
    "retract_speed wipe",
    { retract_length: "1", use_firmware_retraction: "0" },
    { retract_length: "0", use_firmware_retraction: "0" },
  ],
  ["retract_before_wipe", { wipe: "1" }, { wipe: "0" }],
  [
    "retract_restart_extra_toolchange",
    { nozzle_diameter: "0.4,0.4", retract_length_toolchange: "10,10" },
    { nozzle_diameter: "0.4,0.4", retract_length_toolchange: "0,10" },
  ],
];

function preset(keys: string[], values: Values): Config {
  return new Config({ ...Object.fromEntries(keys.map((k) => [k, "1"])), ...values });
}

describe("greyed-out fields", () => {
  test.each(ROWS)("%s", (keys, enabled, disabled) => {
    for (const key of keys.split(" ")) {
      expect(disabledReason(key, preset([key], enabled)), `${key} enabled`).toBeNull();
      expect(disabledReason(key, preset([key], disabled)), `${key} disabled`).not.toBeNull();
    }
  });

  test("every ruled key is a setting of the catalogue", () => {
    expect(RULED_KEYS.filter((k) => !SETTINGS[k])).toEqual([]);
  });

  test("D41: fields the desktop keeps editable with supports off", () => {
    const config = preset(
      [
        "support_material_buildplate_only",
        "support_material_auto",
        "support_material_enforce_layers",
        "raft_first_layer_density",
        "raft_first_layer_expansion",
      ],
      noSupports,
    );
    for (const key of Object.keys(config.preset)) expect(disabledReason(key, config)).toBeNull();
  });

  test("a condition about a setting the presets do not have counts as met", () => {
    expect(disabledReason("brim_width", new Config({ brim_width: "5" }))).toBeNull();
    expect(disabledReason("fill_angle", new Config({ fill_angle: "45" }))).toBeNull();
  });
});

const BASE: Values = {
  layer_height: "0.2",
  first_layer_height: "0.2",
  spiral_vase: "0",
  perimeters: "3",
  top_solid_layers: "4",
  fill_density: "15%",
  fill_pattern: "gyroid",
  support_material: "0",
  support_material_auto: "0",
  support_material_enforce_layers: "0",
  thin_walls: "0",
  overhangs: "0",
  wipe_tower: "0",
  support_material_style: "grid",
  support_material_contact_distance: "0.2",
  support_material_synchronize_layers: "0",
  support_material_extruder: "1",
  support_material_interface_extruder: "1",
  automatic_extrusion_widths: "0",
  extrusion_width: "0.45",
  perimeter_extrusion_width: "0",
  use_firmware_retraction: "0",
  wipe: "1",
  gcode_flavor: "marlin",
  silent_mode: "1",
  single_extruder_multi_material: "0",
  nozzle_diameter: "0.4,0.6",
  thumbnails: "32x32/PNG",
  thumbnails_format: "PNG",
};

const start = (values: Values = {}): Editor => createEditor({ ...BASE, ...values });

describe("confirmations", () => {
  test("spiral vase: Yes applies the whole list", () => {
    const asked = edit(start(), "spiral_vase", "1");
    expect(asked.pending?.dialog.id).toBe("spiral_vase");
    const done = answer(asked, true);
    expect(done.pending).toBeNull();
    expect(done.overrides).toMatchObject({
      spiral_vase: "1",
      perimeters: "1",
      top_solid_layers: "0",
      fill_density: "0%",
    });
  });

  test("spiral vase: No turns it off", () => {
    expect(answer(edit(start(), "spiral_vase", "1"), false).overrides).toEqual({});
  });

  test("D47: asked again on a later change that breaks the vase", () => {
    const on = answer(edit(start(), "spiral_vase", "1"), true);
    const again = edit(on, "perimeters", "2");
    expect(again.pending?.dialog.id).toBe("spiral_vase");
    expect(answer(again, false).overrides.spiral_vase).toBeUndefined();
  });

  test("supports with overhang detection off", () => {
    const asked = edit(start(), "support_material", "1");
    expect(asked.pending?.dialog.id).toBe("supports_overhangs");
    expect(answer(asked, true).overrides.overhangs).toBe("1");
    expect(answer(asked, false).overrides.overhangs).toBeUndefined();
    expect(answer(asked, false).overrides.support_material).toBe("1");
  });

  test("D36: supports on also turns automatic supports on, and says so", () => {
    const on = edit(start({ overhangs: "1" }), "support_material", "1");
    expect(on.overrides.support_material_auto).toBe("1");
    expect(on.auto).toEqual(["support_material_auto"]);
    const off = edit(on, "support_material", "0");
    expect(off.overrides).toEqual({});
    expect(off.auto).toEqual([]);
  });

  test("solid infill with a pattern that cannot be solid", () => {
    const asked = edit(start(), "fill_density", "100");
    expect(asked.pending?.dialog.id).toBe("solid_infill_pattern");
    expect(answer(asked, true).overrides).toEqual({
      fill_density: "100%",
      fill_pattern: "rectilinear",
    });
    expect(answer(asked, false).overrides).toEqual({});
  });

  test("solid infill: choosing a bad pattern while the preset is solid", () => {
    const asked = edit(
      start({ fill_density: "100%", fill_pattern: "rectilinear" }),
      "fill_pattern",
      "gyroid",
    );
    expect(asked.pending?.dialog.id).toBe("solid_infill_pattern");
    expect(answer(asked, false).overrides).toEqual({});
  });

  test.each(["layer_height", "first_layer_height"])("%s = 0 becomes 0.01 (OK only)", (key) => {
    const asked = edit(start(), key, "0");
    expect(asked.pending?.dialog.no).toBeNull();
    expect(answer(asked, true).overrides[key]).toBe("0.01");
  });

  test("wipe tower with synchronised layers needed", () => {
    const base = start({ support_material: "1", support_material_contact_distance: "0" });
    const asked = edit(base, "wipe_tower", "1");
    expect(asked.pending?.dialog.id).toBe("wipe_tower_sync");
    expect(answer(asked, true).overrides.support_material_synchronize_layers).toBe("1");
    expect(answer(asked, false).overrides.wipe_tower).toBeUndefined();
  });

  test("wipe tower with support extruders", () => {
    const asked = edit(start({ support_material: "1" }), "wipe_tower", "1");
    expect(asked.pending?.dialog.id).toBe("wipe_tower_extruders");
    expect(answer(asked, true).overrides).toMatchObject({
      support_material_extruder: "0",
      support_material_interface_extruder: "0",
    });
  });

  test("automatic extrusion widths", () => {
    const asked = edit(start(), "automatic_extrusion_widths", "1");
    expect(asked.pending?.dialog.id).toBe("automatic_widths");
    expect(answer(asked, true).overrides.extrusion_width).toBe("0");
    expect(answer(asked, false).overrides).toEqual({});
  });

  test("firmware retraction with wipe", () => {
    const asked = edit(start({ wipe: "1,1" }), "use_firmware_retraction", "1");
    expect(asked.pending?.dialog.id).toBe("firmware_retraction_wipe");
    expect(answer(asked, true).overrides.wipe).toBe("0,0");
  });

  test("non-Marlin firmware turns stealth mode off", () => {
    const asked = edit(start(), "gcode_flavor", "klipper");
    expect(asked.pending?.dialog.id).toBe("silent_mode");
    expect(answer(asked, true).overrides).toEqual({ gcode_flavor: "klipper", silent_mode: "0" });
  });

  test("single extruder multimaterial needs equal nozzles", () => {
    const asked = edit(start(), "single_extruder_multi_material", "1");
    expect(asked.pending?.dialog.id).toBe("semm_nozzles");
    expect(answer(asked, true).overrides.nozzle_diameter).toBe("0.4,0.4");
    expect(answer(asked, false).overrides).toEqual({});
  });

  test("editing a nozzle on such a printer", () => {
    const base = start({ single_extruder_multi_material: "1", nozzle_diameter: "0.4,0.4" });
    const asked = edit(base, "nozzle_diameter", "0.6");
    expect(asked.pending?.dialog.id).toBe("semm_nozzle_edit");
    expect(answer(asked, true).overrides.nozzle_diameter).toBe("0.6,0.6");
    expect(answer(asked, false).overrides).toEqual({});
  });

  test("thumbnails_format follows the thumbnails, silently", () => {
    const done = edit(start(), "thumbnails", "64x64/QOI, 32x32/PNG");
    expect(done.pending).toBeNull();
    expect(done.overrides.thumbnails_format).toBe("QOI");
  });

  test("loading presets: supports going on with overhangs off asks", () => {
    const done = changePresets(start(), { ...BASE, support_material: "1" });
    expect(done.pending?.dialog.id).toBe("supports_overhangs");
    expect(done.overrides).toEqual({});
  });

  test("an edit is refused while a confirmation is open", () => {
    const asked = edit(start(), "spiral_vase", "1");
    expect(edit(asked, "perimeters", "5")).toBe(asked);
  });
});

describe("changes", () => {
  test("typing the preset value back drops the override", () => {
    const changed = edit(start(), "layer_height", "0.3");
    expect(changed.overrides).toEqual({ layer_height: "0.3" });
    expect(edit(changed, "layer_height", "0.20").overrides).toEqual({});
  });

  test("an invalid text is kept as a draft and never sent (D47)", () => {
    const bad = edit(start(), "perimeters", "abc");
    expect(bad.overrides).toEqual({});
    expect(bad.drafts.perimeters).toEqual({ text: "abc", error: { code: "not_a_number" } });
    expect(edit(bad, "perimeters", "4").drafts).toEqual({});
  });

  test("a list keeps the other extruders' values (R14)", () => {
    expect(edit(start(), "nozzle_diameter", "0.5").overrides.nozzle_diameter).toBe("0.5,0.6");
  });

  test("a setting the presets lack cannot be changed", () => {
    const editor = start();
    expect(edit(editor, "brim_width", "5")).toBe(editor);
  });

  test("reset drops one or all changes", () => {
    let editor = edit(start(), "layer_height", "0.3");
    editor = edit(editor, "perimeters", "5");
    expect(reset(editor, "perimeters").overrides).toEqual({ layer_height: "0.3" });
    expect(reset(editor).overrides).toEqual({});
  });
});
