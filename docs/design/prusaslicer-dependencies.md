# PrusaSlicer 2.9.7 — dependencies between settings

Design reference: when the desktop GUI greys a field out, changes other values, or hides a page.
Setting names, pages and modes: [`prusaslicer-parameters.md`](prusaslicer-parameters.md). Settings listed
there under "Not in the web UI" are left out here.

Source: `prusa3d/PrusaSlicer` tag `version_2.9.7` (`ConfigManipulation.cpp`, `Tab.cpp`, `Field.cpp`), read on 2026-12-01.
Transcribed by hand from the code and not compared with the running desktop GUI.

## Editable only when

A field is greyed out (not hidden) when its condition is false. Fields not listed are always editable.

**Supports or raft** below means `support_material` on or `raft_layers` > 0.

### Print Settings

#### Perimeters, shells, seams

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

#### Infill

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

#### Acceleration

| Fields | Editable when |
| --- | --- |
| `perimeter_acceleration`, `infill_acceleration`, `top_solid_infill_acceleration`, `solid_infill_acceleration`, `external_perimeter_acceleration`, `bridge_acceleration`, `first_layer_acceleration`, `wipe_tower_acceleration` | `default_acceleration` > 0 |

#### Skirt and brim

| Fields | Editable when |
| --- | --- |
| `skirt_height` | `skirts` > 0 and `draft_shield` != enabled |
| `skirt_distance`, `draft_shield`, `min_skirt_length` | `skirts` > 0 |
| `brim_width`, `brim_separation` | `brim_type` != no_brim |
| `perimeter_extruder` | `perimeters` > 0 or `brim_type` != no_brim |
| `perimeter_extrusion_width` | `perimeters` > 0 or `skirts` > 0 or `brim_type` != no_brim |
| `support_material_extruder` | supports or raft, or `skirts` > 0 |
| `support_material_speed` | supports or raft, or `brim_type` != no_brim, or `skirts` > 0 |

#### Supports and raft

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

#### Multiple extruders

| Fields | Editable when |
| --- | --- |
| `standby_temperature_delta` | `ooze_prevention` on |
| `wipe_tower_width`, `wipe_tower_brim_width`, `wipe_tower_cone_angle`, `wipe_tower_extra_spacing`, `wipe_tower_extra_flow`, `wipe_tower_bridging`, `wipe_tower_no_sparse_layers`, `single_extruder_multi_material_priming` | `wipe_tower` on |
| `interlocking_beam_width`, `interlocking_orientation`, `interlocking_beam_layer_count`, `interlocking_depth`, `interlocking_boundary_avoidance` | `interlocking_beam` on |
| `mmu_segmented_region_max_width` | `interlocking_beam` off |
| `mmu_segmented_region_interlocking_depth` | `interlocking_beam` off and `mmu_segmented_region_max_width` > 0 |

#### Profile dependencies

| Fields | Editable when |
| --- | --- |
| `compatible_printers_condition` | `compatible_printers` is empty (also in Filament Settings) |

### Filament Settings

#### Cooling

| Fields | Editable when |
| --- | --- |
| `max_fan_speed`, `fan_below_layer_time`, `slowdown_below_layer_time`, `min_print_speed`, `cooling_slowdown_logic` | `cooling` on |
| `min_fan_speed`, `disable_fan_first_layers`, `full_fan_speed_layer` | `cooling` on or `fan_always_on` on |
| `overhang_fan_speed_0`, `overhang_fan_speed_1`, `overhang_fan_speed_2`, `overhang_fan_speed_3` | `enable_dynamic_fan_speeds` on |
| `cooling_perimeter_transition_distance` | `cooling` on and `cooling_slowdown_logic` = consistent_surface |

#### Advanced and dependencies

| Fields | Editable when |
| --- | --- |
| `filament_multitool_ramming_volume`, `filament_multitool_ramming_flow` | `filament_multitool_ramming` on |
| `compatible_prints_condition` | `compatible_prints` is empty |
| `idle_temperature` | its own on/off checkbox is on (off = `nil`) |

#### Filament overrides (each has its own on/off checkbox; off = `nil`, the printer value applies)

| Fields | Editable when |
| --- | --- |
| `filament_retract_speed`, `filament_deretract_speed`, `filament_retract_restart_extra`, `filament_retract_before_travel`, `filament_retract_layer_change`, `filament_wipe`, `filament_retract_before_wipe` | `filament_retract_length` is not overridden with 0 |
| `filament_retract_lift` | `filament_travel_ramping_lift` is not overridden with on |
| `filament_travel_max_lift`, `filament_travel_slope`, `filament_travel_lift_before_obstacle` | `filament_travel_ramping_lift` is not overridden with off |
| `filament_retract_lift_above`, `filament_retract_lift_below` | not both `filament_travel_max_lift` and `filament_retract_lift` overridden with 0 |

### Printer Settings

#### General and custom G-code

| Fields | Editable when |
| --- | --- |
| `single_extruder_multi_material`, `toolchange_gcode` | more than one extruder |
| `silent_mode` | `gcode_flavor` = marlin or marlin2 |

#### Extruder N (each condition reads the values of that extruder)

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

## Values the GUI changes by itself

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

## Checks on typed values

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

## Pages that appear only sometimes

| Page | Shown when |
| --- | --- |
| *Extruder N* page | one page per extruder |
| *Single extruder MM setup* page | more than one extruder and `single_extruder_multi_material` on |

## What this means for the web UI

- These rules live in the desktop GUI. This document does not establish what the CLI does with a
  combination the GUI would not allow.
- The `.ini` profile gives the starting values; conditions must be evaluated on profile plus overrides.
