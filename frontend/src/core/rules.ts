// Dependencies between settings, transcribed from docs/design/claude-design-brief.md §3 (D41,
// D46, D47; R18). Do not add rules of your own: the rules are those of the desktop program.
// Conditions read the preset values plus the user's changes. A condition about a key the presets
// do not have counts as met, so a field is never greyed out for something unknown.
import { setting } from "./catalog.ts";
import type { Config, Values } from "./config.ts";
import { sameRaw, sameValue, splitStrings } from "./values.ts";

// --- Greyed-out fields ------------------------------------------------------------------------

/** Why a field is greyed out: an i18n key under `reason.`. */
export type Reason = string;

interface Requirement {
  reason: Reason;
  met: (c: Config) => boolean;
}

/** `met` is skipped (counts as true) when one of `keys` is not in the presets. */
function need(reason: Reason, keys: string[], met: (c: Config) => boolean): Requirement {
  return { reason, met: (c) => keys.some((k) => !c.has(k)) || met(c) };
}

const positive = (key: string, reason: Reason) => need(reason, [key], (c) => c.num(key) > 0);
const on = (key: string, reason: Reason) => need(reason, [key], (c) => c.on(key));
const off = (key: string, reason: Reason) => need(reason, [key], (c) => !c.on(key));
const is = (key: string, value: string, reason: Reason) =>
  need(reason, [key], (c) => c.first(key) === value);
const isNot = (key: string, value: string, reason: Reason) =>
  need(reason, [key], (c) => c.first(key) !== value);

const supportsOrRaft = (c: Config) => c.on("support_material") || c.num("raft_layers") > 0;
const SUPPORTS = need("supports_or_raft", ["support_material"], supportsOrRaft);
const perimeters = positive("perimeters", "perimeters");
const infill = positive("fill_density", "infill");
const solidLayers = need(
  "solid_layers",
  ["top_solid_layers", "bottom_solid_layers"],
  (c) => c.num("top_solid_layers") > 0 || c.num("bottom_solid_layers") > 0,
);
const spiralOff = off("spiral_vase", "spiral_vase_off");
const raft = positive("raft_layers", "raft");
const contactNotZero = need(
  "contact_distance",
  ["support_material_contact_distance"],
  (c) => c.num("support_material_contact_distance") !== 0,
);
const interfaceLayers = positive("support_material_interface_layers", "interface_layers");
const brim = isNot("brim_type", "no_brim", "brim");
const skirt = positive("skirts", "skirts");
const multipleExtruders = need(
  "multiple_extruders",
  ["nozzle_diameter"],
  (c) => c.items("nozzle_diameter").length > 1,
);

/** A filament override that is not set (`nil`) never forbids anything. */
const overriddenWith = (c: Config, key: string, value: string) =>
  c.has(key) && c.first(key) === value;

const RULES = new Map<string, Requirement[]>();

function rule(keys: string, ...requirements: Requirement[]): void {
  for (const key of keys.split(" ")) RULES.set(key, requirements);
}

// Perimeters, shells, seams
rule(
  "extra_perimeters extra_perimeters_on_overhangs overhangs seam_position staggered_inner_seams " +
    "external_perimeters_first external_perimeter_extrusion_width perimeter_speed " +
    "small_perimeter_speed external_perimeter_speed enable_dynamic_overhang_speeds gap_fill_speed",
  perimeters,
);
rule("thin_walls", is("perimeter_generator", "classic", "classic_generator"));
rule(
  "overhang_speed_0 overhang_speed_1 overhang_speed_2 overhang_speed_3",
  on("enable_dynamic_overhang_speeds", "dynamic_overhang_speeds"),
);
const shellThickness = isNot("ensure_vertical_shell_thickness", "disabled", "vertical_shells");
rule(
  "top_solid_min_thickness",
  spiralOff,
  positive("top_solid_layers", "top_layers"),
  shellThickness,
);
rule(
  "bottom_solid_min_thickness",
  spiralOff,
  positive("bottom_solid_layers", "bottom_layers"),
  shellThickness,
);
rule("scarf_seam_placement", spiralOff);
rule(
  "scarf_seam_only_on_smooth scarf_seam_start_height scarf_seam_entire_loop scarf_seam_length " +
    "scarf_seam_max_segment_length scarf_seam_on_inner_perimeters",
  spiralOff,
  isNot("scarf_seam_placement", "nowhere", "scarf_seam"),
);
rule("avoid_crossing_curled_overhangs", off("avoid_crossing_perimeters", "crossing_off"));
rule("avoid_crossing_perimeters", off("avoid_crossing_curled_overhangs", "curled_off"));
rule("avoid_crossing_perimeters_max_detour", on("avoid_crossing_perimeters", "crossing_on"));
rule(
  "wall_transition_length wall_transition_filter_deviation wall_transition_angle " +
    "wall_distribution_count min_feature_size min_bead_width",
  is("perimeter_generator", "arachne", "arachne_generator"),
);

// Infill
rule(
  "fill_pattern solid_infill_every_layers solid_infill_below_area infill_extruder " +
    "infill_anchor_max automatic_infill_combination",
  infill,
);
rule("infill_every_layers", infill, off("automatic_infill_combination", "auto_combination_off"));
rule(
  "automatic_infill_combination_max_layer_height",
  infill,
  on("automatic_infill_combination", "auto_combination_on"),
);
rule("infill_anchor", infill, positive("infill_anchor_max", "anchor_max"));
rule(
  "top_fill_pattern bottom_fill_pattern infill_first solid_infill_extruder " +
    "solid_infill_extrusion_width solid_infill_speed",
  solidLayers,
);
rule(
  "fill_angle bridge_angle infill_extrusion_width infill_speed bridge_speed over_bridge_speed",
  need(
    "infill_or_solid_layers",
    ["fill_density", "top_solid_layers", "bottom_solid_layers"],
    (c) =>
      c.num("fill_density") > 0 ||
      c.num("top_solid_layers") > 0 ||
      c.num("bottom_solid_layers") > 0,
  ),
);
rule(
  "top_infill_extrusion_width top_solid_infill_speed",
  need(
    "top_layers",
    ["top_solid_layers"],
    (c) =>
      c.num("top_solid_layers") > 0 || (c.on("spiral_vase") && c.num("bottom_solid_layers") > 0),
  ),
);
rule("ironing_type ironing_flowrate ironing_spacing ironing_speed", on("ironing", "ironing"));

// Acceleration
rule(
  "perimeter_acceleration infill_acceleration top_solid_infill_acceleration " +
    "solid_infill_acceleration external_perimeter_acceleration bridge_acceleration " +
    "first_layer_acceleration wipe_tower_acceleration",
  positive("default_acceleration", "default_acceleration"),
);

// Skirt and brim
rule("skirt_height", skirt, isNot("draft_shield", "enabled", "draft_shield"));
rule("skirt_distance draft_shield min_skirt_length", skirt);
rule("brim_width brim_separation", brim);
rule(
  "perimeter_extruder",
  need(
    "perimeters_or_brim",
    ["perimeters", "brim_type"],
    (c) => c.num("perimeters") > 0 || c.first("brim_type") !== "no_brim",
  ),
);
rule(
  "perimeter_extrusion_width",
  need(
    "perimeters_skirt_or_brim",
    ["perimeters", "brim_type", "skirts"],
    (c) => c.num("perimeters") > 0 || c.num("skirts") > 0 || c.first("brim_type") !== "no_brim",
  ),
);
rule(
  "support_material_extruder",
  need(
    "supports_raft_or_skirt",
    ["support_material", "skirts"],
    (c) => supportsOrRaft(c) || c.num("skirts") > 0,
  ),
);
rule(
  "support_material_speed",
  need(
    "supports_raft_brim_or_skirt",
    ["support_material", "brim_type", "skirts"],
    (c) => supportsOrRaft(c) || c.first("brim_type") !== "no_brim" || c.num("skirts") > 0,
  ),
);

// Supports and raft
rule(
  "support_material_style support_material_pattern support_material_with_sheath " +
    "support_material_spacing support_material_angle support_material_interface_pattern " +
    "support_material_interface_layers dont_support_bridges support_material_extrusion_width " +
    "support_material_contact_distance support_material_xy_spacing",
  SUPPORTS,
);
rule("support_material_threshold", SUPPORTS, on("support_material_auto", "support_auto"));
rule("support_material_bottom_contact_distance", SUPPORTS, contactNotZero);
rule(
  "support_material_closing_radius",
  SUPPORTS,
  is("support_material_style", "snug", "snug_style"),
);
rule(
  "support_material_synchronize_layers",
  SUPPORTS,
  need(
    "contact_distance_zero",
    ["support_material_contact_distance"],
    (c) => c.num("support_material_contact_distance") === 0,
  ),
);
rule(
  "support_material_bottom_interface_layers support_material_interface_spacing " +
    "support_material_interface_extruder support_material_interface_speed " +
    "support_material_interface_contact_loops",
  SUPPORTS,
  interfaceLayers,
);
rule(
  "support_tree_angle support_tree_angle_slow support_tree_branch_diameter " +
    "support_tree_branch_diameter_angle support_tree_branch_diameter_double_wall " +
    "support_tree_tip_diameter support_tree_branch_distance support_tree_top_rate",
  is("support_material_style", "organic", "organic_style"),
  need(
    "supports_or_enforced",
    ["support_material"],
    (c) => c.on("support_material") || c.num("support_material_enforce_layers") > 0,
  ),
);
rule("raft_contact_distance", raft, contactNotZero);
rule("raft_expansion first_layer_acceleration_over_raft first_layer_speed_over_raft", raft);

// Multiple extruders
rule("standby_temperature_delta", on("ooze_prevention", "ooze_prevention"));
rule(
  "wipe_tower_width wipe_tower_brim_width wipe_tower_cone_angle wipe_tower_extra_spacing " +
    "wipe_tower_extra_flow wipe_tower_bridging wipe_tower_no_sparse_layers " +
    "single_extruder_multi_material_priming",
  on("wipe_tower", "wipe_tower"),
);
rule(
  "interlocking_beam_width interlocking_orientation interlocking_beam_layer_count " +
    "interlocking_depth interlocking_boundary_avoidance",
  on("interlocking_beam", "interlocking_on"),
);
rule("mmu_segmented_region_max_width", off("interlocking_beam", "interlocking_off"));
rule(
  "mmu_segmented_region_interlocking_depth",
  off("interlocking_beam", "interlocking_off"),
  positive("mmu_segmented_region_max_width", "segmented_width"),
);

// Profile dependencies
rule(
  "compatible_printers_condition",
  need("no_compatible_printers", ["compatible_printers"], (c) =>
    c.emptyStrings("compatible_printers"),
  ),
);
rule(
  "compatible_prints_condition",
  need("no_compatible_prints", ["compatible_prints"], (c) => c.emptyStrings("compatible_prints")),
);

// Filament cooling
const cooling = on("cooling", "cooling");
rule(
  "max_fan_speed fan_below_layer_time slowdown_below_layer_time min_print_speed " +
    "cooling_slowdown_logic",
  cooling,
);
rule(
  "min_fan_speed disable_fan_first_layers full_fan_speed_layer",
  need(
    "cooling_or_fan",
    ["cooling", "fan_always_on"],
    (c) => c.on("cooling") || c.on("fan_always_on"),
  ),
);
rule(
  "overhang_fan_speed_0 overhang_fan_speed_1 overhang_fan_speed_2 overhang_fan_speed_3",
  on("enable_dynamic_fan_speeds", "dynamic_fan_speeds"),
);
rule(
  "cooling_perimeter_transition_distance",
  cooling,
  is("cooling_slowdown_logic", "consistent_surface", "consistent_surface"),
);
rule(
  "filament_multitool_ramming_volume filament_multitool_ramming_flow",
  on("filament_multitool_ramming", "multitool_ramming"),
);

// Filament overrides
rule(
  "filament_retract_speed filament_deretract_speed filament_retract_restart_extra " +
    "filament_retract_before_travel filament_retract_layer_change filament_wipe " +
    "filament_retract_before_wipe",
  {
    reason: "filament_retraction_zero",
    met: (c) => !(c.has("filament_retract_length") && c.num("filament_retract_length") === 0),
  },
);
rule("filament_retract_lift", {
  reason: "filament_ramping_on",
  met: (c) => !overriddenWith(c, "filament_travel_ramping_lift", "1"),
});
rule("filament_travel_max_lift filament_travel_slope filament_travel_lift_before_obstacle", {
  reason: "filament_ramping_off",
  met: (c) => !overriddenWith(c, "filament_travel_ramping_lift", "0"),
});
rule("filament_retract_lift_above filament_retract_lift_below", {
  reason: "filament_no_lift",
  met: (c) =>
    !(
      c.has("filament_travel_max_lift") &&
      c.num("filament_travel_max_lift") === 0 &&
      c.has("filament_retract_lift") &&
      c.num("filament_retract_lift") === 0
    ),
});

// Printer
rule("single_extruder_multi_material toolchange_gcode", multipleExtruders);
rule(
  "silent_mode",
  need("marlin", ["gcode_flavor"], (c) => /^marlin2?$/.test(c.first("gcode_flavor"))),
);
rule("retract_length", off("use_firmware_retraction", "firmware_retraction_off"));
rule("retract_lift", off("travel_ramping_lift", "ramping_off"));
rule(
  "travel_max_lift travel_slope travel_lift_before_obstacle",
  on("travel_ramping_lift", "ramping_on"),
);
rule(
  "retract_before_travel",
  need(
    "retraction",
    ["retract_length"],
    (c) => c.num("retract_length") > 0 || c.on("use_firmware_retraction"),
  ),
);
rule(
  "retract_lift_above retract_lift_below",
  need("nozzle_lifts", ["travel_ramping_lift"], (c) =>
    c.on("travel_ramping_lift") ? c.num("travel_max_lift") > 0 : c.num("retract_lift") > 0,
  ),
);
rule(
  "retract_speed deretract_speed retract_restart_extra wipe",
  positive("retract_length", "retraction_length"),
  off("use_firmware_retraction", "firmware_retraction_off"),
);
rule("retract_before_wipe", on("wipe", "wipe"));
rule("retract_length_toolchange", multipleExtruders);
rule(
  "retract_restart_extra_toolchange",
  multipleExtruders,
  positive("retract_length_toolchange", "toolchange_retraction"),
);

/** Why `key` is greyed out, or null when it can be edited. */
export function disabledReason(key: string, config: Config): Reason | null {
  return RULES.get(key)?.find((r) => !r.met(config))?.reason ?? null;
}

export const RULED_KEYS: readonly string[] = [...RULES.keys()];
export const REASONS: readonly string[] = [
  ...new Set([...RULES.values()].flatMap((list) => list.map((r) => r.reason))),
].sort();

/** The single-extruder MM page exists only with several extruders on such a printer (brief §3). */
export function pageVisible(tab: string, page: string, config: Config): boolean {
  if (tab === "printer" && page === "single_extruder_mm_setup") {
    return (
      config.items("nozzle_diameter").length > 1 && config.on("single_extruder_multi_material")
    );
  }
  return true;
}

// --- Values the GUI changes by itself (brief §3, "Values the GUI changes by itself") ------------

/** Writes a value as an override, or drops the override when it equals the preset. */
export function withValue(config: Config, overrides: Values, key: string, raw: string): Values {
  const next = { ...overrides };
  const preset = config.preset[key];
  if (preset === undefined) return next;
  const spec = setting(key);
  if (spec ? sameRaw(spec, preset, raw) : preset === raw) delete next[key];
  else next[key] = raw;
  return next;
}

export const DIALOG_IDS = [
  "layer_height_zero",
  "first_layer_height_zero",
  "spiral_vase",
  "wipe_tower_sync",
  "wipe_tower_extruders",
  "supports_overhangs",
  "solid_infill_pattern",
  "automatic_widths",
  "firmware_retraction_wipe",
  "silent_mode",
  "semm_nozzles",
  "semm_nozzle_edit",
] as const;
export type DialogId = (typeof DIALOG_IDS)[number];

/** One change inside a confirmation: `value` is the raw `.ini` value to set. */
export interface Patch {
  key: string;
  value: string;
}

export interface Dialog {
  id: DialogId;
  /** applied on Yes (or OK) */
  yes: Patch[];
  /** applied on No; null = an OK-only dialog. `revert` drops the user's change instead. */
  no: Patch[] | "revert" | null;
}

const WIDTH_KEYS = [
  "extrusion_width",
  "first_layer_extrusion_width",
  "perimeter_extrusion_width",
  "external_perimeter_extrusion_width",
  "infill_extrusion_width",
  "solid_infill_extrusion_width",
  "top_infill_extrusion_width",
  "support_material_extrusion_width",
];

function all(config: Config, key: string, value: string): string {
  const items = config.items(key);
  return items.length > 1 ? items.map(() => value).join(",") : value;
}

function patches(config: Config, list: [string, string][]): Patch[] {
  return list.filter(([key]) => config.has(key)).map(([key, value]) => ({ key, value }));
}

function differs(config: Config, list: [string, string][]): Patch[] {
  return patches(config, list).filter(({ key, value }) => {
    const spec = setting(key);
    const raw = config.raw(key)!;
    return spec ? !sameValue(spec, raw, value) : raw !== value;
  });
}

interface Check {
  id: DialogId;
  /** the check runs when one of these keys changes */
  watch: string[];
  run: (after: Config, before: Config, changed: string) => Dialog | null;
}

const copyFirst = (c: Config, keys: string[]): Patch[] =>
  keys
    .filter((key) => c.has(key))
    .map((key) => ({ key, value: all(c, key, c.first(key)) }))
    .filter(({ key, value }) => c.raw(key) !== value);

const NOZZLE_KEYS = ["nozzle_diameter", "nozzle_high_flow"];

const CHECKS: Check[] = [
  ...(["layer_height", "first_layer_height"] as const).map(
    (key): Check => ({
      id: `${key}_zero`,
      watch: [key],
      run: (c) =>
        c.has(key) && c.num(key) === 0 && !c.first(key).endsWith("%")
          ? { id: `${key}_zero`, yes: [{ key, value: "0.01" }], no: null }
          : null,
    }),
  ),
  {
    id: "spiral_vase",
    watch: [
      "spiral_vase",
      "perimeters",
      "top_solid_layers",
      "fill_density",
      "support_material",
      "support_material_enforce_layers",
      "thin_walls",
    ],
    run: (c) => {
      if (!c.on("spiral_vase")) return null;
      const yes = differs(c, [
        ["perimeters", "1"],
        ["top_solid_layers", "0"],
        ["fill_density", "0%"],
        ["support_material", "0"],
        ["support_material_enforce_layers", "0"],
        ["thin_walls", "0"],
      ]);
      return yes.length
        ? { id: "spiral_vase", yes, no: [{ key: "spiral_vase", value: "0" }] }
        : null;
    },
  },
  ...(["wipe_tower_sync", "wipe_tower_extruders"] as const).map(
    (id): Check => ({
      id,
      watch: [
        "wipe_tower",
        "support_material",
        "support_material_style",
        "support_material_contact_distance",
        "support_material_synchronize_layers",
        "support_material_extruder",
        "support_material_interface_extruder",
      ],
      run: (c) => {
        if (!c.on("wipe_tower") || !c.on("support_material")) return null;
        if (c.first("support_material_style") === "organic") return null;
        const zero = c.num("support_material_contact_distance") === 0;
        const no = [{ key: "wipe_tower", value: "0" }];
        if (id === "wipe_tower_sync") {
          if (!zero || !c.has("support_material_synchronize_layers")) return null;
          if (c.on("support_material_synchronize_layers")) return null;
          return { id, yes: [{ key: "support_material_synchronize_layers", value: "1" }], no };
        }
        if (zero) return null;
        const yes = differs(c, [
          ["support_material_extruder", "0"],
          ["support_material_interface_extruder", "0"],
        ]);
        return yes.length ? { id, yes, no } : null;
      },
    }),
  ),
  {
    id: "supports_overhangs",
    watch: ["support_material"],
    run: (c, before) =>
      c.on("support_material") &&
      !before.on("support_material") &&
      c.has("overhangs") &&
      !c.on("overhangs")
        ? { id: "supports_overhangs", yes: [{ key: "overhangs", value: "1" }], no: [] }
        : null,
  },
  {
    id: "solid_infill_pattern",
    watch: ["fill_density", "fill_pattern"],
    run: (c) => {
      const allowed = setting("top_fill_pattern")?.enum ?? [];
      if (c.num("fill_density") !== 100 || !c.has("fill_pattern")) return null;
      if (allowed.includes(c.first("fill_pattern"))) return null;
      const preset = c.preset.fill_density;
      return {
        id: "solid_infill_pattern",
        yes: [{ key: "fill_pattern", value: "rectilinear" }],
        // A preset that is itself solid cannot be gone back to: the change is undone instead.
        no:
          preset === undefined || Number.parseFloat(preset) === 100
            ? "revert"
            : [{ key: "fill_density", value: preset }],
      };
    },
  },
  {
    id: "automatic_widths",
    watch: ["automatic_extrusion_widths", ...WIDTH_KEYS],
    run: (c) => {
      if (!c.on("automatic_extrusion_widths")) return null;
      const yes = differs(
        c,
        WIDTH_KEYS.map((key): [string, string] => [key, "0"]),
      );
      return yes.length
        ? { id: "automatic_widths", yes, no: [{ key: "automatic_extrusion_widths", value: "0" }] }
        : null;
    },
  },
  {
    id: "firmware_retraction_wipe",
    watch: ["use_firmware_retraction", "wipe"],
    run: (c) => {
      if (!c.on("use_firmware_retraction") || !c.items("wipe").includes("1")) return null;
      return {
        id: "firmware_retraction_wipe",
        yes: [{ key: "wipe", value: all(c, "wipe", "0") }],
        no: [{ key: "use_firmware_retraction", value: "0" }],
      };
    },
  },
  {
    id: "silent_mode",
    watch: ["gcode_flavor"],
    run: (c) =>
      c.on("silent_mode") && c.has("gcode_flavor") && !/^marlin2?$/.test(c.first("gcode_flavor"))
        ? { id: "silent_mode", yes: [{ key: "silent_mode", value: "0" }], no: null }
        : null,
  },
  {
    id: "semm_nozzles",
    watch: ["single_extruder_multi_material"],
    run: (c) => {
      if (!c.on("single_extruder_multi_material")) return null;
      const yes = copyFirst(c, NOZZLE_KEYS);
      return yes.length
        ? { id: "semm_nozzles", yes, no: [{ key: "single_extruder_multi_material", value: "0" }] }
        : null;
    },
  },
  {
    id: "semm_nozzle_edit",
    watch: NOZZLE_KEYS,
    run: (c, _before, changed) => {
      if (!c.on("single_extruder_multi_material")) return null;
      const yes = copyFirst(c, [changed]);
      return yes.length ? { id: "semm_nozzle_edit", yes, no: "revert" } : null;
    },
  },
];

/** The first confirmation that a change of `changed` from `before` to `after` calls for. */
export function nextDialog(
  after: Config,
  before: Config,
  changed: readonly string[],
  answered: readonly string[] = [],
): Dialog | null {
  for (const check of CHECKS) {
    if (answered.includes(check.id)) continue;
    const key = check.watch.find((k) => changed.includes(k));
    if (key === undefined) continue;
    const dialog = check.run(after, before, key);
    if (dialog) return dialog;
  }
  return null;
}

/** Keys whose effective value differs between two configurations. */
export function changedKeys(before: Config, after: Config): string[] {
  const keys = new Set([...Object.keys(before.preset), ...Object.keys(after.preset)]);
  return [...keys].filter((k) => before.raw(k) !== after.raw(k));
}

// --- Changes made without asking (D36 and the silent thumbnails_format) -------------------------

export interface Auto {
  overrides: Values;
  /** keys changed on the user's behalf and shown with a note (D36) */
  added: string[];
}

export function automaticChanges(
  after: Config,
  before: Config,
  autoAdded: ReadonlySet<string>,
): Auto {
  let overrides = after.overrides;
  const added: string[] = [];
  // D36: turning supports on also turns automatic supports on.
  if (after.on("support_material") && !before.on("support_material")) {
    // Only when the preset has it off: a user who turned it off keeps that choice.
    if (after.preset.support_material_auto?.startsWith("0") && !after.on("support_material_auto")) {
      overrides = withValue(after, overrides, "support_material_auto", "1");
      added.push("support_material_auto");
    }
  } else if (!after.on("support_material") && autoAdded.has("support_material_auto")) {
    const next = { ...overrides };
    delete next.support_material_auto;
    overrides = next;
  }
  if (before.raw("thumbnails") !== after.raw("thumbnails") && after.has("thumbnails_format")) {
    if (after.raw("thumbnails") === after.preset.thumbnails) {
      const next = { ...overrides };
      delete next.thumbnails_format;
      return { overrides: next, added };
    }
    const first = splitStrings(after.raw("thumbnails") ?? "")[0] ?? "";
    const format = /\/(PNG|JPG|QOI)/i.exec(first)?.[1]?.toUpperCase();
    if (format) overrides = withValue(after, overrides, "thumbnails_format", format);
  }
  return { overrides, added };
}
