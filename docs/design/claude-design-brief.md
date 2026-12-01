# PocketSlicer — settings for the web UI

For Claude Design: which settings the web UI has, which come first, and how they relate.

Condensed from [`prusaslicer-parameters.md`](prusaslicer-parameters.md),
[`prusaslicer-parameters.csv`](prusaslicer-parameters.csv) (also has the Italian names, and the tooltips
in English) and [`prusaslicer-dependencies.md`](prusaslicer-dependencies.md). Decisions (D34–D41) live in
[`DECISIONS.md`](../../DECISIONS.md), which wins over this file.

## 1. Modes

| Mode (en / it) | Shows | Catalogue entries |
| --- | --- | --- |
| Simple / Semplice | entries marked `[S]` in §4, plus one quick sub-setting (§2) | 40 + 1 |
| Advanced / Avanzata | all of §4: PrusaSlicer's Advanced and Expert modes are merged into it | 336 |

- The quick settings (§2) are the main screen, which has no mode toggle (D38).
- One settings screen has the Simple / Advanced toggle and shows the full list of the chosen mode (D38).
- Settings are organised in tabs (Print, Filament, Printer), then page, then group. The Printer tab is a
  separate section, because a wrong value there can cause trouble on the machine.
- A changed value is valid for the current slice only. Nothing is saved back to a preset.
- `extruders_count` is not a setting key: leave it out, so Advanced has one setting less than the entries.
  `compatible_printers` and its condition appear in two tabs.

## 2. Quick settings

Six items changed on the fly from the main screen. The chosen presets give the starting values.

| # | Quick setting (en / it) | Main control | Sub-settings |
| --- | --- | --- | --- |
| 1 | Layer height / Altezza layer | `layer_height` (mm) | `first_layer_height` (mm only) |
| 2 | Infill / Riempimento | `fill_density` (0–100 %) | `fill_pattern` (18 patterns) |
| 3 | Walls and shells / Pareti | `perimeters` (integer) | `top_solid_layers`, `bottom_solid_layers` |
| 4 | Supports / Supporti | `support_material` (on/off) | `support_material_buildplate_only` (on/off), `support_material_style` (`grid`, `snug`, `organic`) |
| 5 | Brim / Brim | `brim_type` (`no_brim`, `outer_only`, `inner_only`, `outer_and_inner`) | `brim_width` (0–200 mm) |
| 6 | Temperatures / Temperature | none: the item groups four values (°C) | nozzle: `first_layer_temperature`, `temperature`; bed: `first_layer_bed_temperature`, `bed_temperature` |

Relations inside the quick settings:

- Item 4: `support_material_style` is the only quick setting that is not `[S]`; it is shown with the quick settings anyway.
- Item 4: the app has no tool to paint where supports go, so turning supports on also turns on
  `support_material_auto` if the preset has it off (D36).
- Greyed out: `fill_pattern` when `fill_density` is 0; `support_material_style` when supports are off
  and there is no raft; `brim_width` with `no_brim`.
- Item 6 belongs to the filament preset; the other items belong to the print preset.
- Changing them can trigger the confirmations of §3, for example supports on while `overhangs` is off,
  or `fill_density` = 100 with a pattern that does not allow it.

## 3. How settings relate

- Conditions are evaluated on preset values plus the user's changes.
- A field whose condition is false is **greyed out, not hidden**.
- When one setting forces others, the desktop program usually shows a dialog (Yes / No, or OK only; one
  change is silent). `thumbnails_format`, named below, is not an entry of §4.
- These rules come from the desktop program. It is not established what the engine does with a
  combination the desktop program would not allow.
- The server rejects an invalid value; it does not adjust it. `fill_density` is sent with `%`.
  `perimeter_acceleration = 25`, `infill_acceleration = 50` and
  `skirt_height = -1` are refused.
- `first_layer_height` is offered in mm only: the engine, not the server, refuses a percentage that does
  not fit the nozzle.
- A setting that the chosen presets do not contain cannot be changed.
- Never show: machine limits, print host settings, post-processing scripts, binary G-code.

### Editable only when

A field is greyed out (not hidden) when its condition is false. Fields not listed are always editable.

**Supports or raft** below means `support_material` on or `raft_layers` > 0.

#### Print Settings

##### Perimeters, shells, seams

| Fields | Editable when |
| --- | --- |
| `extra_perimeters`, `extra_perimeters_on_overhangs`, `overhangs`, `seam_position`, `staggered_inner_seams`, `external_perimeters_first`, `external_perimeter_extrusion_width`, `perimeter_speed`, `small_perimeter_speed`, `external_perimeter_speed`, `enable_dynamic_overhang_speeds`, `gap_fill_speed` | `perimeters` > 0 |
| `thin_walls` | `perimeter_generator` = classic (this rule replaces the perimeter count one) |
| `overhang_speed_0`, `overhang_speed_1`, `overhang_speed_2`, `overhang_speed_3` | `enable_dynamic_overhang_speeds` on |
| `top_solid_min_thickness` | `spiral_vase` off and `top_solid_layers` > 0 and `ensure_vertical_shell_thickness` != disabled |
| `bottom_solid_min_thickness` | `spiral_vase` off and `bottom_solid_layers` > 0 and `ensure_vertical_shell_thickness` != disabled |
| `scarf_seam_placement` | `spiral_vase` off |
| `scarf_seam_only_on_smooth`, `scarf_seam_start_height`, `scarf_seam_entire_loop`, `scarf_seam_length`, `scarf_seam_max_segment_length`, `scarf_seam_on_inner_perimeters` | `spiral_vase` off and `scarf_seam_placement` != nowhere |
| `avoid_crossing_curled_overhangs` | `avoid_crossing_perimeters` off |
| `avoid_crossing_perimeters` | `avoid_crossing_curled_overhangs` off |
| `avoid_crossing_perimeters_max_detour` | `avoid_crossing_perimeters` on |
| `wall_transition_length`, `wall_transition_filter_deviation`, `wall_transition_angle`, `wall_distribution_count`, `min_feature_size`, `min_bead_width` | `perimeter_generator` = arachne |

##### Infill

| Fields | Editable when |
| --- | --- |
| `fill_pattern`, `solid_infill_every_layers`, `solid_infill_below_area`, `infill_extruder`, `infill_anchor_max`, `automatic_infill_combination` | `fill_density` > 0 |
| `infill_every_layers` | `fill_density` > 0 and `automatic_infill_combination` off |
| `automatic_infill_combination_max_layer_height` | `fill_density` > 0 and `automatic_infill_combination` on |
| `infill_anchor` | `fill_density` > 0 and `infill_anchor_max` > 0 |
| `top_fill_pattern`, `bottom_fill_pattern`, `infill_first`, `solid_infill_extruder`, `solid_infill_extrusion_width`, `solid_infill_speed` | `top_solid_layers` > 0 or `bottom_solid_layers` > 0 |
| `fill_angle`, `bridge_angle`, `infill_extrusion_width`, `infill_speed`, `bridge_speed`, `over_bridge_speed` | `fill_density` > 0 or `top_solid_layers` > 0 or `bottom_solid_layers` > 0 |
| `top_infill_extrusion_width`, `top_solid_infill_speed` | `top_solid_layers` > 0, or `spiral_vase` on and `bottom_solid_layers` > 0 |
| `ironing_type`, `ironing_flowrate`, `ironing_spacing`, `ironing_speed` | `ironing` on |

##### Acceleration

| Fields | Editable when |
| --- | --- |
| `perimeter_acceleration`, `infill_acceleration`, `top_solid_infill_acceleration`, `solid_infill_acceleration`, `external_perimeter_acceleration`, `bridge_acceleration`, `first_layer_acceleration`, `wipe_tower_acceleration` | `default_acceleration` > 0 |

##### Skirt and brim

| Fields | Editable when |
| --- | --- |
| `skirt_height` | `skirts` > 0 and `draft_shield` != enabled |
| `skirt_distance`, `draft_shield`, `min_skirt_length` | `skirts` > 0 |
| `brim_width`, `brim_separation` | `brim_type` != no_brim |
| `perimeter_extruder` | `perimeters` > 0 or `brim_type` != no_brim |
| `perimeter_extrusion_width` | `perimeters` > 0 or `skirts` > 0 or `brim_type` != no_brim |
| `support_material_extruder` | supports or raft, or `skirts` > 0 |
| `support_material_speed` | supports or raft, or `brim_type` != no_brim, or `skirts` > 0 |

##### Supports and raft

| Fields | Editable when |
| --- | --- |
| `support_material_style`, `support_material_pattern`, `support_material_with_sheath`, `support_material_spacing`, `support_material_angle`, `support_material_interface_pattern`, `support_material_interface_layers`, `dont_support_bridges`, `support_material_extrusion_width`, `support_material_contact_distance`, `support_material_xy_spacing` | supports or raft |
| `support_material_threshold` | supports or raft, and `support_material_auto` on |
| `support_material_bottom_contact_distance` | supports or raft, and `support_material_contact_distance` != 0 |
| `support_material_closing_radius` | supports or raft, and `support_material_style` = snug |
| `support_material_synchronize_layers` | supports or raft, and `support_material_contact_distance` = 0 |
| `support_material_bottom_interface_layers`, `support_material_interface_spacing`, `support_material_interface_extruder`, `support_material_interface_speed`, `support_material_interface_contact_loops` | supports or raft, and `support_material_interface_layers` > 0 |
| `support_tree_angle`, `support_tree_angle_slow`, `support_tree_branch_diameter`, `support_tree_branch_diameter_angle`, `support_tree_branch_diameter_double_wall`, `support_tree_tip_diameter`, `support_tree_branch_distance`, `support_tree_top_rate` | `support_material_style` = organic and (`support_material` on or `support_material_enforce_layers` > 0) |
| `raft_contact_distance` | `raft_layers` > 0 and `support_material_contact_distance` != 0 |
| `raft_expansion`, `first_layer_acceleration_over_raft`, `first_layer_speed_over_raft` | `raft_layers` > 0 |

##### Multiple extruders

| Fields | Editable when |
| --- | --- |
| `standby_temperature_delta` | `ooze_prevention` on |
| `wipe_tower_width`, `wipe_tower_brim_width`, `wipe_tower_cone_angle`, `wipe_tower_extra_spacing`, `wipe_tower_extra_flow`, `wipe_tower_bridging`, `wipe_tower_no_sparse_layers`, `single_extruder_multi_material_priming` | `wipe_tower` on |
| `interlocking_beam_width`, `interlocking_orientation`, `interlocking_beam_layer_count`, `interlocking_depth`, `interlocking_boundary_avoidance` | `interlocking_beam` on |
| `mmu_segmented_region_max_width` | `interlocking_beam` off |
| `mmu_segmented_region_interlocking_depth` | `interlocking_beam` off and `mmu_segmented_region_max_width` > 0 |

##### Profile dependencies

| Fields | Editable when |
| --- | --- |
| `compatible_printers_condition` | `compatible_printers` is empty (also in Filament Settings) |

#### Filament Settings

##### Cooling

| Fields | Editable when |
| --- | --- |
| `max_fan_speed`, `fan_below_layer_time`, `slowdown_below_layer_time`, `min_print_speed`, `cooling_slowdown_logic` | `cooling` on |
| `min_fan_speed`, `disable_fan_first_layers`, `full_fan_speed_layer` | `cooling` on or `fan_always_on` on |
| `overhang_fan_speed_0`, `overhang_fan_speed_1`, `overhang_fan_speed_2`, `overhang_fan_speed_3` | `enable_dynamic_fan_speeds` on |
| `cooling_perimeter_transition_distance` | `cooling` on and `cooling_slowdown_logic` = consistent_surface |

##### Advanced and dependencies

| Fields | Editable when |
| --- | --- |
| `filament_multitool_ramming_volume`, `filament_multitool_ramming_flow` | `filament_multitool_ramming` on |
| `compatible_prints_condition` | `compatible_prints` is empty |
| `idle_temperature` | its own on/off checkbox is on (off = `nil`) |

##### Filament overrides (each has its own on/off checkbox; off = `nil`, not set by the filament)

| Fields | Editable when |
| --- | --- |
| `filament_retract_speed`, `filament_deretract_speed`, `filament_retract_restart_extra`, `filament_retract_before_travel`, `filament_retract_layer_change`, `filament_wipe`, `filament_retract_before_wipe` | `filament_retract_length` is not overridden with 0 |
| `filament_retract_lift` | `filament_travel_ramping_lift` is not overridden with on |
| `filament_travel_max_lift`, `filament_travel_slope`, `filament_travel_lift_before_obstacle` | `filament_travel_ramping_lift` is not overridden with off |
| `filament_retract_lift_above`, `filament_retract_lift_below` | not both `filament_travel_max_lift` and `filament_retract_lift` overridden with 0 |

#### Printer Settings

##### General and custom G-code

| Fields | Editable when |
| --- | --- |
| `single_extruder_multi_material`, `toolchange_gcode` | more than one extruder |
| `silent_mode` | `gcode_flavor` = marlin or marlin2 |

##### Extruder N (each condition reads the values of that extruder)

| Fields | Editable when |
| --- | --- |
| `retract_length` | `use_firmware_retraction` off |
| `retract_lift` | `travel_ramping_lift` off |
| `travel_max_lift`, `travel_slope`, `travel_lift_before_obstacle` | `travel_ramping_lift` on |
| `retract_before_travel` | `retract_length` > 0 or `use_firmware_retraction` on |
| `retract_lift_above`, `retract_lift_below` | the nozzle lifts: ramping on and `travel_max_lift` > 0, or ramping off and `retract_lift` > 0 |
| `retract_speed`, `deretract_speed`, `retract_restart_extra`, `wipe` | `retract_length` > 0 and `use_firmware_retraction` off |
| `retract_before_wipe` | `wipe` on |
| `retract_length_toolchange` | more than one extruder |
| `retract_restart_extra_toolchange` | more than one extruder and `retract_length_toolchange` > 0 |

### Values the GUI changes by itself

Most changes show a dialog: Yes / No where both outcomes are listed, OK only where the last column says
"no choice". The `thumbnails_format` change is silent. Per-object settings are not covered.

| Trigger | On "Yes" | On "No" |
| --- | --- | --- |
| `layer_height` = 0 | set it to 0.01 | no choice |
| `first_layer_height` = 0 | set it to 0.01 | no choice |
| `spiral_vase` on | `perimeters` = 1, `top_solid_layers` = 0, `fill_density` = 0, `support_material` off, `support_material_enforce_layers` = 0, `thin_walls` off | `spiral_vase` off |
| `wipe_tower` and `support_material` on, style not organic, `support_material_contact_distance` = 0, `support_material_synchronize_layers` off | `support_material_synchronize_layers` on | `wipe_tower` off |
| `wipe_tower` and `support_material` on, style not organic, contact distance != 0, a support extruder != 0 | `support_material_extruder` = 0, `support_material_interface_extruder` = 0 | `wipe_tower` off |
| `support_material` turned on with `overhangs` off (asked each time supports go from off to on, also by loading a preset; a saved user preset that already has this combination is exempt only when it is the first one loaded) | `overhangs` on | nothing changes |
| `fill_density` = 100 with a `fill_pattern` that is not also a `top_fill_pattern` value | `fill_pattern` = rectilinear | `fill_density` goes back to the preset value |
| `automatic_extrusion_widths` on with any extrusion width != 0 | `extrusion_width`, `first_layer_extrusion_width`, `perimeter_extrusion_width`, `external_perimeter_extrusion_width`, `infill_extrusion_width`, `solid_infill_extrusion_width`, `top_infill_extrusion_width`, `support_material_extrusion_width` = 0 | `automatic_extrusion_widths` off |
| `use_firmware_retraction` on with `wipe` on (checked when an Extruder page refreshes) | `wipe` off on all extruders | `use_firmware_retraction` off |
| `gcode_flavor` changed to a non-Marlin flavor with `silent_mode` on | `silent_mode` off | no choice |
| `single_extruder_multi_material` on, extruders with different `nozzle_diameter` or `nozzle_high_flow` | copy the first extruder's values to all | `single_extruder_multi_material` off |
| `nozzle_diameter` or `nozzle_high_flow` edited on a single-extruder multimaterial printer | apply the new value to all extruders | the edit is undone |
| `thumbnails` edited | `thumbnails_format` follows the first format in the list | no choice |

### Checks on typed values

| Input | What the GUI does |
| --- | --- |
| Decimal or percent field out of its range | error, value clamped to the limit |
| `extrusion_multiplier` out of range | asks Yes / No; No restores the previous value |
| `%` typed in a decimal field, or in a per-extruder or per-filament percent field (`retract_before_wipe`, `filament_retract_before_wipe`, `filament_shrinkage_compensation_xy`, `filament_shrinkage_compensation_z`, `filament_purge_multiplier`) | error, value reset to the field minimum |
| Integer field out of its range | clamped silently while typing; with no minimum in the source the floor is 0 |
| Text that is not a number in a numeric field | "Invalid numeric input" error |
| Custom G-code containing reserved keywords | warning that lists them |
| `custom_parameters_print`, `custom_parameters_filament`, `custom_parameters_printer` that cannot be parsed | "Unable to parse custom parameters" error |
| `%` typed in `first_layer_height` | error, value set to 0.01 |
| "mm or %" field above its largest plausible mm value | asks "Do you mean X%?"; Yes appends `%` |
| The same, for `infill_anchor` and `infill_anchor_max` | asks only above 100 |
| `thumbnails` | checks the format, rewrites it in normal form or shows an error |

### Pages that appear only sometimes

| Page | Shown when |
| --- | --- |
| *Extruder N* page | one page per extruder |
| *Single extruder MM setup* page | more than one extruder and `single_extruder_multi_material` on |

## 4. All settings

`[S]` = visible in Simple mode; every entry is visible in Advanced mode. Format: label, key, type,
unit, range or values. An empty side of a range has no limit. Types ending in `s` hold a list (in the
Filament tab and in "per extruder" entries, one value per filament or extruder, except the
compatibility lists). "can be off" = has
its own on/off checkbox; off means the filament does not set it. "custom" = needs its own editor.

### Print Settings

#### Layers and perimeters

**Layer height**

- [S] Layer height · `layer_height` · float · mm · 0..
- [S] First layer height · `first_layer_height` · float_or_percent · mm · 0..

**Vertical shells**

- [S] Perimeters · `perimeters` · int · (minimum) · 0..10000
- [S] Spiral vase · `spiral_vase` · bool

**Horizontal shells**

- [S] Solid layers: Top · `top_solid_layers` · int · 0..
- [S] Solid layers: Bottom · `bottom_solid_layers` · int · 0..
- [S] Minimum shell thickness: Top · `top_solid_min_thickness` · float · mm · 0..
- [S] Minimum shell thickness: Bottom · `bottom_solid_min_thickness` · float · mm · 0..

**Quality (slower slicing)**

- Extra perimeters if needed · `extra_perimeters` · bool
- Extra perimeters on overhangs (Experimental) · `extra_perimeters_on_overhangs` · bool
- Ensure vertical shell thickness · `ensure_vertical_shell_thickness` · enum · disabled, partial, enabled
- Avoid crossing curled overhangs (Experimental) · `avoid_crossing_curled_overhangs` · bool
- Avoid crossing perimeters · `avoid_crossing_perimeters` · bool
- Avoid crossing perimeters - Max detour length · `avoid_crossing_perimeters_max_detour` · float_or_percent · mm or % (zero to disable) · 0..
- Detect thin walls · `thin_walls` · bool
- Thick bridges · `thick_bridges` · bool
- Detect bridging perimeters · `overhangs` · bool

**Advanced**

- [S] Seam position · `seam_position` · enum · random, nearest, aligned, rear
- Seam gap distance · `seam_gap_distance` · float_or_percent · mm or %
- Staggered inner seams · `staggered_inner_seams` · bool
- Scarf joint placement · `scarf_seam_placement` · enum · nowhere, contours, everywhere
- Scarf joint only on smooth perimeters · `scarf_seam_only_on_smooth` · bool
- Scarf start height · `scarf_seam_start_height` · percent · % · 0..100
- Scarf joint around entire perimeter · `scarf_seam_entire_loop` · bool
- Scarf joint length · `scarf_seam_length` · float · mm · 0..
- Max scarf joint segment length · `scarf_seam_max_segment_length` · float · mm · 0.15..
- Scarf joint on inner perimeters · `scarf_seam_on_inner_perimeters` · bool
- External perimeters first · `external_perimeters_first` · bool
- Fill gaps · `gap_fill_enabled` · bool
- Perimeter generator · `perimeter_generator` · enum · classic, arachne

**Fuzzy skin (experimental)**

- [S] Fuzzy Skin · `fuzzy_skin` · enum · none, external, all
- Fuzzy skin thickness · `fuzzy_skin_thickness` · float · mm · 0..
- Fuzzy skin point distance · `fuzzy_skin_point_dist` · float · mm · 0..

**Only one perimeter**

- Single perimeter on top surfaces · `top_one_perimeter_type` · enum · none, top, topmost
- Only one perimeter on first layer · `only_one_perimeter_first_layer` · bool

#### Infill

**Infill**

- [S] Fill density · `fill_density` · percent · % · 0..100
- [S] Fill pattern · `fill_pattern` · enum · rectilinear, alignedrectilinear, grid, triangles, stars, cubic, line, concentric, honeycomb, 3dhoneycomb, gyroid, hilbertcurve, archimedeanchords, octagramspiral, adaptivecubic, supportcubic, lightning, zigzag
- Length of the infill anchor · `infill_anchor` · float_or_percent · mm or %
- Maximum length of the infill anchor · `infill_anchor_max` · float_or_percent · mm or %
- [S] Top fill pattern · `top_fill_pattern` · enum · rectilinear, monotonic, monotoniclines, alignedrectilinear, concentric, hilbertcurve, archimedeanchords, octagramspiral
- [S] Bottom fill pattern · `bottom_fill_pattern` · enum · rectilinear, monotonic, monotoniclines, alignedrectilinear, concentric, hilbertcurve, archimedeanchords, octagramspiral

**Ironing**

- Enable ironing · `ironing` · bool
- Ironing Type · `ironing_type` · enum · top, topmost, solid
- Flow rate · `ironing_flowrate` · percent · % · 0..
- Spacing between ironing passes · `ironing_spacing` · float · mm · 0..

**Reducing printing time**

- Automatic infill combination · `automatic_infill_combination` · bool
- Automatic infill combination - Max layer height · `automatic_infill_combination_max_layer_height` · float_or_percent
- Combine infill every · `infill_every_layers` · int · layers · 1..

**Advanced**

- Solid infill every · `solid_infill_every_layers` · int · layers · 0..
- Fill angle · `fill_angle` · float · ° · 0..360
- Solid infill threshold area · `solid_infill_below_area` · float · mm² · 0..
- Bridging angle · `bridge_angle` · float · ° · 0..
- Only retract when crossing perimeters · `only_retract_when_crossing_perimeters` · bool
- Infill before perimeters · `infill_first` · bool

#### Skirt and brim

**Skirt**

- Loops (minimum) · `skirts` · int · 0..
- [S] Distance from brim/object · `skirt_distance` · float · mm · 0..
- Skirt height · `skirt_height` · int · layers
- Draft shield · `draft_shield` · enum · disabled, limited, enabled
- Minimal filament extrusion length · `min_skirt_length` · float · mm · 0..

**Brim**

- [S] Brim type · `brim_type` · enum · no_brim, outer_only, inner_only, outer_and_inner
- [S] Brim width · `brim_width` · float · mm · 0..200
- Brim separation gap · `brim_separation` · float · mm · 0..

#### Support material

**Support material**

- [S] Generate support material · `support_material` · bool
- [S] Auto generated supports · `support_material_auto` · bool
- Overhang threshold · `support_material_threshold` · int · ° · 0..90
- Enforce support for the first · `support_material_enforce_layers` · int · layers · 0..
- First layer density · `raft_first_layer_density` · percent · % · 10..100
- First layer expansion · `raft_first_layer_expansion` · float · mm · 0..

**Raft**

- Raft layers · `raft_layers` · int · layers · 0..
- Raft contact Z distance · `raft_contact_distance` · float · mm · 0..
- Raft expansion · `raft_expansion` · float · mm · 0..

**Options for support material and raft**

- Style · `support_material_style` · enum · grid, snug, organic
- Top contact Z distance · `support_material_contact_distance` · float · mm
- Bottom contact Z distance · `support_material_bottom_contact_distance` · float · mm
- Pattern · `support_material_pattern` · enum · rectilinear, rectilinear-grid, honeycomb
- With sheath around the support · `support_material_with_sheath` · bool
- Pattern spacing · `support_material_spacing` · float · mm · 0..
- Pattern angle · `support_material_angle` · float · ° · 0..359
- Closing radius · `support_material_closing_radius` · float · mm · 0..
- Top interface layers · `support_material_interface_layers` · int · layers · 0..
- Bottom interface layers · `support_material_bottom_interface_layers` · int · layers · -1..
- Interface pattern · `support_material_interface_pattern` · enum · auto, rectilinear, concentric
- Interface pattern spacing · `support_material_interface_spacing` · float · mm · 0..
- Interface loops · `support_material_interface_contact_loops` · bool
- [S] Support on build plate only · `support_material_buildplate_only` · bool
- XY separation between an object and its support · `support_material_xy_spacing` · float_or_percent · mm or % · 0..
- Don't support bridges · `dont_support_bridges` · bool
- Synchronize with object layers · `support_material_synchronize_layers` · bool

**Organic supports**

- Maximum Branch Angle · `support_tree_angle` · float · ° · 0..85
- Preferred Branch Angle · `support_tree_angle_slow` · float · ° · 10..85
- Branch Diameter · `support_tree_branch_diameter` · float · mm · 0.1..100
- Branch Diameter Angle · `support_tree_branch_diameter_angle` · float · ° · 0..15
- Branch Diameter with double walls · `support_tree_branch_diameter_double_wall` · float · mm · 0..100
- Tip Diameter · `support_tree_tip_diameter` · float · mm · 0.1..100
- Branch Distance · `support_tree_branch_distance` · float
- Branch Density · `support_tree_top_rate` · percent · % · 5..

#### Speed

**Speed for print moves**

- Perimeters · `perimeter_speed` · float · mm/s · 0..
- Small perimeters · `small_perimeter_speed` · float_or_percent · mm/s or % · 0..
- External perimeters · `external_perimeter_speed` · float_or_percent · mm/s or % · 0..
- Infill · `infill_speed` · float · mm/s · 0..
- Solid infill · `solid_infill_speed` · float_or_percent · mm/s or % · 0..
- Top solid infill · `top_solid_infill_speed` · float_or_percent · mm/s or % · 0..
- Support material · `support_material_speed` · float · mm/s · 0..
- Support material interface · `support_material_interface_speed` · float_or_percent · mm/s or % · 0..
- Bridges · `bridge_speed` · float · mm/s · 0..
- Over bridges · `over_bridge_speed` · float_or_percent · mm/s or % · 0..
- Gap fill · `gap_fill_speed` · float · mm/s · 0..
- Ironing · `ironing_speed` · float · mm/s · 0..

**Dynamic overhang speed**

- Enable dynamic overhang speeds · `enable_dynamic_overhang_speeds` · bool
- speed for 0% overlap (bridge) · `overhang_speed_0` · float_or_percent · mm/s or % · 0..
- speed for 25% overlap · `overhang_speed_1` · float_or_percent · mm/s or % · 0..
- speed for 50% overlap · `overhang_speed_2` · float_or_percent · mm/s or % · 0..
- speed for 75% overlap · `overhang_speed_3` · float_or_percent · mm/s or % · 0..

**Speed for non-print moves**

- Travel · `travel_speed` · float · mm/s · 1..
- Z travel · `travel_speed_z` · float · mm/s · 0..

**Modifiers**

- First layer speed · `first_layer_speed` · float_or_percent · mm/s or % · 0..
- First layer solid infill speed · `first_layer_infill_speed` · float_or_percent · mm/s or % · 0..
- Speed of object first layer over raft interface · `first_layer_speed_over_raft` · float_or_percent · mm/s or % · 0..

**Acceleration control (advanced)**

- External perimeters · `external_perimeter_acceleration` · float · mm/s²
- Perimeters · `perimeter_acceleration` · float · mm/s²
- Top solid infill · `top_solid_infill_acceleration` · float · mm/s² · 0..
- Solid infill · `solid_infill_acceleration` · float · mm/s² · 0..
- Infill · `infill_acceleration` · float · mm/s² · 0..
- Bridge · `bridge_acceleration` · float · mm/s² · 0..
- First layer · `first_layer_acceleration` · float · mm/s² · 0..
- First object layer over raft interface · `first_layer_acceleration_over_raft` · float · mm/s² · 0..
- Wipe tower · `wipe_tower_acceleration` · float · mm/s² · 0..
- Travel · `travel_acceleration` · float · mm/s² · 0..
- Travel short distance acceleration · `travel_short_distance_acceleration` · float · mm/s² · 0..
- Default · `default_acceleration` · float · mm/s² · 0..

**Autospeed (advanced)**

- Max print speed · `max_print_speed` · float · mm/s · 1..
- Max volumetric speed · `max_volumetric_speed` · float · mm³/s · 0..

**Pressure equalizer (experimental)**

- Max volumetric slope positive · `max_volumetric_extrusion_rate_slope_positive` · float · mm³/s² · 0..
- Max volumetric slope negative · `max_volumetric_extrusion_rate_slope_negative` · float · mm³/s² · 0..

#### Multiple Extruders

**Extruders**

- Perimeter extruder · `perimeter_extruder` · int · 1..
- Infill extruder · `infill_extruder` · int · 1..
- Solid infill extruder · `solid_infill_extruder` · int · 1..
- Support material/raft/skirt extruder · `support_material_extruder` · int · 0..
- Support material/raft interface extruder · `support_material_interface_extruder` · int · 0..
- Wipe tower extruder · `wipe_tower_extruder` · int · 0..
- Bed temperature by extruder · `bed_temperature_extruder` · int · 0..

**Ooze prevention**

- Enable · `ooze_prevention` · bool
- Temperature variation · `standby_temperature_delta` · int · ∆°C · -1500..1500

**Wipe tower**

- Enable · `wipe_tower` · bool
- Width · `wipe_tower_width` · float · mm
- Wipe tower brim width · `wipe_tower_brim_width` · float · mm · 0..
- Maximal bridging distance · `wipe_tower_bridging` · float · mm
- Stabilization cone apex angle · `wipe_tower_cone_angle` · float · ° · 0..90
- Wipe tower purge lines spacing · `wipe_tower_extra_spacing` · percent · % · 100..300
- Extra flow for purging · `wipe_tower_extra_flow` · percent · % · 100..300
- No sparse layers (EXPERIMENTAL) · `wipe_tower_no_sparse_layers` · bool
- Prime all printing extruders · `single_extruder_multi_material_priming` · bool

**Advanced**

- Toolchange ordering · `toolchange_ordering` · enum · optimized, cyclic
- Interface shells · `interface_shells` · bool
- Maximum width of a segmented region · `mmu_segmented_region_max_width` · float · mm (zero to disable) · 0..
- Interlocking depth of a segmented region · `mmu_segmented_region_interlocking_depth` · float · mm (zero to disable) · 0..
- Use beam interlocking · `interlocking_beam` · bool
- Interlocking beam width · `interlocking_beam_width` · float · mm · 0.1..
- Interlocking direction · `interlocking_orientation` · float · ° · 0..360
- Interlocking beam layers · `interlocking_beam_layer_count` · int · 1..
- Interlocking depth · `interlocking_depth` · int · 1..
- Interlocking boundary avoidance · `interlocking_boundary_avoidance` · int · 0..

#### Advanced

**Extrusion width**

- Default extrusion width · `extrusion_width` · float_or_percent · mm or % · 0..1000
- First layer · `first_layer_extrusion_width` · float_or_percent · mm or % · 0..
- Perimeters · `perimeter_extrusion_width` · float_or_percent · mm or % · 0..
- External perimeters · `external_perimeter_extrusion_width` · float_or_percent · mm or % · 0..
- Infill · `infill_extrusion_width` · float_or_percent · mm or % · 0..
- Solid infill · `solid_infill_extrusion_width` · float_or_percent · mm or % · 0..
- Top solid infill · `top_infill_extrusion_width` · float_or_percent · mm or % · 0..
- Support material · `support_material_extrusion_width` · float_or_percent · mm or % · 0..
- Automatic extrusion widths calculation · `automatic_extrusion_widths` · bool

**Overlap**

- Infill/perimeters overlap · `infill_overlap` · float_or_percent · mm or %

**Flow**

- Bridge flow ratio · `bridge_flow_ratio` · float · 0..2

**Slicing**

- Slice gap closing radius · `slice_closing_radius` · float · mm · 0..
- Slicing Mode · `slicing_mode` · enum · regular, even_odd, close_holes
- Slice resolution · `resolution` · float · mm · 0..
- G-code resolution · `gcode_resolution` · float · mm · 0..
- Arc fitting · `arc_fitting` · enum · disabled, emit_center
- XY Size Compensation · `xy_size_compensation` · float · mm
- Elephant foot compensation · `elefant_foot_compensation` · float · mm · 0..

**Arachne perimeter generator**

- Perimeter transitioning threshold angle · `wall_transition_angle` · float · ° · 1..59
- Perimeter transitioning filter margin · `wall_transition_filter_deviation` · float_or_percent · mm or % · 0..
- Perimeter transition length · `wall_transition_length` · float_or_percent · mm or % · 0..
- Perimeter distribution count · `wall_distribution_count` · int · 1..
- Minimum perimeter width · `min_bead_width` · float_or_percent · mm or % · 0..
- Minimum feature size · `min_feature_size` · float_or_percent · mm or % · 0..

**Custom parameters**

- Custom print parameters · `custom_parameters_print` · string

#### Output options

**Sequential printing**

- Complete individual objects · `complete_objects` · bool

**Output file**

- Verbose G-code · `gcode_comments` · bool
- Label objects · `gcode_label_objects` · enum · disabled, octoprint, firmware
- Output filename format · `output_filename_format` · string

**Other**

- G-code substitutions · `gcode_substitutions` · strings · custom

#### Notes

**Notes**

- Configuration notes · `notes` · string

#### Dependencies

**Profile dependencies**

- Compatible printers · `compatible_printers` · strings · custom
- Compatible printers condition · `compatible_printers_condition` · string

### Filament Settings

#### Filament

**Filament**

- [S] Color · `filament_colour` · strings
- [S] Diameter · `filament_diameter` · floats · mm · 0..
- Extrusion multiplier · `extrusion_multiplier` · floats · ..2
- [S] Density · `filament_density` · floats · g/cm³ · 0..
- [S] Cost · `filament_cost` · floats · money/kg · 0..
- [S] Spool weight · `filament_spool_weight` · floats · g · 0..

**Temperature**

- [S] Idle temperature · `idle_temperature` · ints · °C · 0..1500 · can be off
- [S] Nozzle: First layer · `first_layer_temperature` · ints · °C · 0..1500
- [S] Nozzle: Other layers · `temperature` · ints · °C · 0..1500
- [S] Bed: First layer · `first_layer_bed_temperature` · ints · °C · ..300
- [S] Bed: Other layers · `bed_temperature` · ints · °C · 0..300
- Chamber: Nominal · `chamber_temperature` · ints · °C · 0..1000
- Chamber: Minimal · `chamber_minimal_temperature` · ints · °C · 0..1000

#### Cooling

**Enable**

- [S] Keep fan always on · `fan_always_on` · bools
- [S] Enable auto cooling · `cooling` · bools
- [S] Cooling slowdown logic · `cooling_slowdown_logic` · enums · uniform_cooling, consistent_surface
- [S] Perimeter transition distance · `cooling_perimeter_transition_distance` · floats · mm · 0..

**Fan settings**

- Fan speed: Min · `min_fan_speed` · ints · % · 0..100
- Fan speed: Max · `max_fan_speed` · ints · % · 0..100
- Bridges fan speed · `bridge_fan_speed` · ints · % · 0..100
- Disable fan for the first · `disable_fan_first_layers` · ints · layers · 0..1000
- Full fan speed at layer · `full_fan_speed_layer` · ints · 0..1000

**Dynamic fan speeds**

- Enable dynamic fan speeds · `enable_dynamic_fan_speeds` · bools
- speed for 0% overlap (bridge) · `overhang_fan_speed_0` · ints · % · 0..100
- speed for 25% overlap · `overhang_fan_speed_1` · ints · % · 0..100
- speed for 50% overlap · `overhang_fan_speed_2` · ints · % · 0..100
- speed for 75% overlap · `overhang_fan_speed_3` · ints · % · 0..100

**Cooling thresholds**

- Enable fan if layer print time is below · `fan_below_layer_time` · ints · approximate seconds · 0..1000
- Slow down if layer print time is below · `slowdown_below_layer_time` · ints · approximate seconds · 0..1000
- Min print speed · `min_print_speed` · floats · mm/s · 0..

#### Advanced

**Filament properties**

- Filament type · `filament_type` · strings
- Soluble material · `filament_soluble` · bools
- Abrasive material · `filament_abrasive` · bools

**Print speed override**

- Max volumetric speed · `filament_max_volumetric_speed` · floats · mm³/s · 0..
- Max non-crossing infill speed · `filament_infill_max_speed` · floats · mm/s · 0..
- Max crossing infill speed · `filament_infill_max_crossing_speed` · floats · mm/s · 0..

**Shrinkage compensation**

- Shrinkage compensation XY · `filament_shrinkage_compensation_xy` · percents · % · -10..10
- Shrinkage compensation Z · `filament_shrinkage_compensation_z` · percents · % · -10..10

**Wipe tower parameters**

- Minimal purge on wipe tower · `filament_minimal_purge_on_wipe_tower` · floats · mm³ · 0..

**Toolchange parameters with single extruder MM printers**

- Loading speed at the start · `filament_loading_speed_start` · floats · mm/s · 0..
- Loading speed · `filament_loading_speed` · floats · mm/s · 0..
- Unloading speed at the start · `filament_unloading_speed_start` · floats · mm/s · 0..
- Unloading speed · `filament_unloading_speed` · floats · mm/s · 0..
- Filament load time · `filament_load_time` · floats · s · 0..
- Filament unload time · `filament_unload_time` · floats · s · 0..
- Delay after unloading · `filament_toolchange_delay` · floats · s · 0..
- Number of cooling moves · `filament_cooling_moves` · ints · ..20
- Speed of the first cooling move · `filament_cooling_initial_speed` · floats · mm/s · 0..
- Speed of the last cooling move · `filament_cooling_final_speed` · floats · mm/s · 0..
- Stamping loading speed · `filament_stamping_loading_speed` · floats · mm/s · 0..
- Stamping distance measured from the center of the cooling tube · `filament_stamping_distance` · floats · mm · 0..
- Purge volume multiplier · `filament_purge_multiplier` · percents · % · 0..
- Ramming parameters · `filament_ramming_parameters` · strings · custom

**Toolchange parameters with multi extruder MM printers**

- Enable ramming for multitool setups · `filament_multitool_ramming` · bools
- Multitool ramming volume · `filament_multitool_ramming_volume` · floats · mm³ · 0..
- Multitool ramming flow · `filament_multitool_ramming_flow` · floats · mm³/s · 0..

**Flush parameters (experimental)**

- Flush volume · `filament_flush_volume` · floats · mm³ · 0..
- Flush speed · `filament_flush_speed` · floats · mm/s · 0..

#### Filament Overrides

**Travel lift**

- [S] Lift height · `filament_retract_lift` · floats · mm · can be off
- Use ramping lift · `filament_travel_ramping_lift` · bools · can be off
- Maximum ramping lift · `filament_travel_max_lift` · floats · mm · can be off
- Ramping slope angle · `filament_travel_slope` · floats · ° · can be off
- Steeper ramp before obstacles · `filament_travel_lift_before_obstacle` · bools · can be off
- Only lift Z above · `filament_retract_lift_above` · floats · mm · can be off
- Only lift Z below · `filament_retract_lift_below` · floats · mm · can be off

**Retraction**

- [S] Retraction length · `filament_retract_length` · floats · mm (zero to disable) · can be off
- Retraction Speed · `filament_retract_speed` · floats · mm/s · can be off
- Deretraction Speed · `filament_deretract_speed` · floats · mm/s · can be off
- Deretraction extra length · `filament_retract_restart_extra` · floats · mm · can be off
- Minimum travel after retraction · `filament_retract_before_travel` · floats · mm · can be off
- Retract on layer change · `filament_retract_layer_change` · bools · can be off
- Wipe while retracting · `filament_wipe` · bools · can be off
- Retract amount before wipe · `filament_retract_before_wipe` · percents · % · can be off

**Retraction when tool is disabled**

- Length · `filament_retract_length_toolchange` · floats · mm (zero to disable) · can be off
- Extra length on restart · `filament_retract_restart_extra_toolchange` · floats · mm · can be off

**Seams**

- Seam gap distance · `filament_seam_gap_distance` · floats_or_percents · mm or % · can be off

#### Custom G-code

**Start G-code**

- Start G-code · `start_filament_gcode` · strings

**End G-code**

- End G-code · `end_filament_gcode` · strings

**Custom parameters**

- Custom filament parameters · `custom_parameters_filament` · strings

#### Notes

**Notes**

- Filament notes · `filament_notes` · strings

#### Dependencies

**Profile dependencies**

- Compatible printers · `compatible_printers` · strings · custom
- Compatible printers condition · `compatible_printers_condition` · string
- Compatible print profiles · `compatible_prints` · strings · custom
- Compatible print profiles condition · `compatible_prints_condition` · string

### Printer Settings

#### General

**Size and coordinates**

- Bed shape · `bed_shape` · points · custom
- Max print height · `max_print_height` · float · mm · 0..1200
- Z offset · `z_offset` · float · mm

**Capabilities**

- Extruders · `extruders_count` · int · 1..256 · not a setting key
- Single Extruder Multi Material · `single_extruder_multi_material` · bool

**Firmware**

- G-code flavor · `gcode_flavor` · enum · reprap, reprapfirmware, repetier, teacup, makerware, marlin, marlin2, klipper, sailfish, mach3, machinekit, smoothie, no-extrusion
- G-code thumbnails · `thumbnails` · string
- Supports stealth mode · `silent_mode` · bool
- Supports remaining times · `remaining_times` · bool

**Advanced**

- Use relative E distances · `use_relative_e_distances` · bool
- Use firmware retraction · `use_firmware_retraction` · bool
- Use volumetric E · `use_volumetric_e` · bool
- Enable variable layer height feature · `variable_layer_height` · bool
- Prefer clockwise movements · `prefer_clockwise_movements` · bool

**Sequential printing limits**

- Radius · `extruder_clearance_radius` · float · mm · 0..
- Height · `extruder_clearance_height` · float · mm · 0..

#### Custom G-code

**Start G-code**

- Start G-code · `start_gcode` · string

**Start G-Code options**

- Emit temperature commands automatically · `autoemit_temperature_commands` · bool

**End G-code**

- End G-code · `end_gcode` · string

**Before layer change G-code**

- Before layer change G-code · `before_layer_gcode` · string

**After layer change G-code**

- After layer change G-code · `layer_gcode` · string

**Tool change G-code**

- Tool change G-code · `toolchange_gcode` · string

**Between objects G-code (for sequential printing)**

- Between objects G-code · `between_objects_gcode` · string

**Color Change G-code**

- Color change G-code · `color_change_gcode` · string

**Pause Print G-code**

- Pause Print G-code · `pause_print_gcode` · string

**Template Custom G-code**

- Custom G-code · `template_custom_gcode` · string

**Custom parameters**

- Custom printer parameters · `custom_parameters_printer` · string

#### Extruder 1..N

**Size**

- [S] Nozzle diameter · `nozzle_diameter` · floats · mm · per extruder
- High flow nozzle · `nozzle_high_flow` · bools · per extruder

**Preview**

- [S] Extruder Color · `extruder_colour` · strings · per extruder

**Layer height limits**

- Min · `min_layer_height` · floats · mm · 0.. · per extruder
- Max · `max_layer_height` · floats · mm · 0.. · per extruder

**Position (for multi-extruder printers)**

- Extruder offset · `extruder_offset` · points · mm · per extruder

**Travel lift**

- [S] Lift height · `retract_lift` · floats · mm · 0.. · per extruder
- Use ramping lift · `travel_ramping_lift` · bools · per extruder
- Maximum ramping lift · `travel_max_lift` · floats · mm · 0.. · per extruder
- Ramping slope angle · `travel_slope` · floats · ° · 0..90 · per extruder
- Steeper ramp before obstacles · `travel_lift_before_obstacle` · bools · per extruder
- Only lift: Above Z · `retract_lift_above` · floats · mm · per extruder
- Only lift: Below Z · `retract_lift_below` · floats · mm · per extruder

**Retraction**

- [S] Retraction length · `retract_length` · floats · mm (zero to disable) · per extruder
- Retraction Speed · `retract_speed` · floats · mm/s · per extruder
- Deretraction Speed · `deretract_speed` · floats · mm/s · per extruder
- Deretraction extra length · `retract_restart_extra` · floats · mm · per extruder
- Minimum travel after retraction · `retract_before_travel` · floats · mm · per extruder
- Retract on layer change · `retract_layer_change` · bools · per extruder
- Wipe while retracting · `wipe` · bools · per extruder
- Retract amount before wipe · `retract_before_wipe` · percents · % · per extruder

**Retraction when tool is disabled (advanced settings for multi-extruder setups)**

- Length · `retract_length_toolchange` · floats · mm (zero to disable) · per extruder
- Extra length on restart · `retract_restart_extra_toolchange` · floats · mm · per extruder

#### Single extruder MM setup

**Single extruder multimaterial parameters**

- Cooling tube position · `cooling_tube_retraction` · float · mm · 0..
- Cooling tube length · `cooling_tube_length` · float · mm · 0..
- Filament parking position · `parking_pos_retraction` · float · mm · 0..
- Extra loading distance · `extra_loading_move` · float · mm
- Purging volume · `multimaterial_purging` · float · mm³
- High extruder current on filament swap · `high_current_on_filament_swap` · bool

#### Notes

**Notes**

- Printer notes · `printer_notes` · string
