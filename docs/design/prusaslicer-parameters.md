# PrusaSlicer 2.9.7 — editable FFF parameters

Design reference for the PocketSlicer UI: every setting of the desktop GUI's three FFF tabs, in GUI order,
with page, group, user mode, type, unit and limits. Same data with tooltips: `prusaslicer-parameters.csv`.
Which fields enable or force other fields: [`prusaslicer-dependencies.md`](prusaslicer-dependencies.md).
Blocked settings and machine limits are listed only in [Not in the web UI](#not-in-the-web-ui).
Decisions live in [`DECISIONS.md`](../../DECISIONS.md) (D23–D25, D30, D31, D33).

Source: `prusa3d/PrusaSlicer` tag `version_2.9.7` (`Tab.cpp`, `PrintConfig.cpp`, `PrusaSlicer_it.po`),
read on 2026-12-01; types and limits from `src/pocketslicer/data/option_schema.json`.
Labels are PrusaSlicer's own (AGPL-3.0). SLA settings are not included.

## How to read

- **Mode** is the lowest user mode that shows the setting: `S` Simple (Semplice), `A` Advanced (the
  intermediate level), `E` Expert (Esperto). Each mode also shows everything of the modes before it.
- **CLI flag**: the key with `_` replaced by `-` (`fill_density` → `--fill-density`). The app writes keys into
  the job `.ini` instead. These keys have no flag (they can only come from a loaded `.ini`):
  `compatible_printers`, `compatible_printers_condition`, `compatible_prints`, `compatible_prints_condition`, `default_filament_profile`, `default_print_profile`, `filament_settings_id`, `filament_vendor`, `inherits`, `print_settings_id`, `printer_settings_id`, `printer_vendor`.
- **Range** is `min..max`; an empty side has no limit in the source.
- **API rules for overrides:** `fill_density` must end with `%`; `perimeter_acceleration = 25`,
  `infill_acceleration = 50` and `skirt_height = -1` are refused (D30). A `first_layer_height` in `%`
  is accepted and checked by the engine (D33).
- **Italian** names in brackets come from the official translation; no bracket means the translation is missing or identical to English.
- **Tabs:** the GUI tab titles are Print Settings, Filaments (Filamenti) and Printers (Stampanti).

## Counts

| Tab | Simple | Advanced | Expert | Total |
| --- | --- | --- | --- | --- |
| Print Settings | 20 | 109 | 66 | 195 |
| Filament Settings | 16 | 24 | 44 | 84 |
| Printer Settings | 4 | 24 | 29 | 57 |

Counts are rows of the GUI: per-extruder settings are counted once.

## Visibility rules to keep in mind

- *Extruder N* repeats once per extruder; *Single extruder MM setup* needs more than one extruder and
  `single_extruder_multi_material`.

## Print Settings (Impostazioni Stampa)

### Layers and perimeters (Layer e perimetri)

#### Layer height (Altezza layer)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Layer height (Altezza layer) | `layer_height` | S | float | mm | 0.. |  |
| First layer height (Altezza del primo layer) | `first_layer_height` | S | float_or_percent | mm | 0.. |  |

#### Vertical shells (Pareti verticali)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Perimeters (Perimetri) | `perimeters` | S | int | (minimum) | 0..10000 |  |
| Spiral vase (Vaso a spirale) | `spiral_vase` | S | bool |  |  |  |

#### Horizontal shells (Pareti orizzontali)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Solid layers (Layer solidi): Top (Superiore) | `top_solid_layers` | S | int |  | 0.. |  |
| Solid layers (Layer solidi): Bottom (Inferiore) | `bottom_solid_layers` | S | int |  | 0.. |  |
| Minimum shell thickness (Spessore minimo parete): Top (Superiore) | `top_solid_min_thickness` | S | float | mm | 0.. |  |
| Minimum shell thickness (Spessore minimo parete): Bottom (Inferiore) | `bottom_solid_min_thickness` | S | float | mm | 0.. |  |

#### Quality (slower slicing) (Qualità (slicing più lento))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Extra perimeters if needed (Perimetro aggiuntivo se necessario) | `extra_perimeters` | E | bool |  |  |  |
| Extra perimeters on overhangs (Experimental) (Perimetri aggiuntivi sulle sporgenze (sperimentale)) | `extra_perimeters_on_overhangs` | E | bool |  |  |  |
| Ensure vertical shell thickness (Garantire lo spessore del guscio verticale) | `ensure_vertical_shell_thickness` | A | enum |  | disabled, partial, enabled |  |
| Avoid crossing curled overhangs (Experimental) (Evita attraversamento sporgenze arricciate (Sperimentale)) | `avoid_crossing_curled_overhangs` | E | bool |  |  |  |
| Avoid crossing perimeters (Evita incrocio perimetri) | `avoid_crossing_perimeters` | E | bool |  |  |  |
| Avoid crossing perimeters - Max detour length (Evita incrocio perimetri - Lunghezza massima della deviazione) | `avoid_crossing_perimeters_max_detour` | E | float_or_percent | mm or % (zero to disable) | 0.. |  |
| Detect thin walls (Rileva pareti sottili) | `thin_walls` | A | bool |  |  |  |
| Thick bridges (Ponti spessi) | `thick_bridges` | A | bool |  |  |  |
| Detect bridging perimeters (Rileva perimetri ponte (bridge)) | `overhangs` | A | bool |  |  |  |

#### Advanced (Avanzate)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Seam position (Posizione giunzione) | `seam_position` | S | enum |  | random, nearest, aligned, rear |  |
| Seam gap distance (Distanza tra le giunzioni) | `seam_gap_distance` | A | float_or_percent | mm or % |  |  |
| Staggered inner seams (Giunzioni interne sfalsate) | `staggered_inner_seams` | A | bool |  |  |  |
| Scarf joint placement (Posizionamento dello scarf joint) | `scarf_seam_placement` | A | enum |  | nowhere, contours, everywhere |  |
| Scarf joint only on smooth perimeters (Scarf joint solo sui perimetri lisci) | `scarf_seam_only_on_smooth` | A | bool |  |  |  |
| Scarf start height (Altezza di partenza della giunzione) | `scarf_seam_start_height` | A | percent | % | 0..100 |  |
| Scarf joint around entire perimeter (Scarf joint su tutto il perimetro) | `scarf_seam_entire_loop` | A | bool |  |  |  |
| Scarf joint length (Lunghezza scarf joint) | `scarf_seam_length` | A | float | mm | 0.. |  |
| Max scarf joint segment length (Lunghezza massima del segmento scarf joint) | `scarf_seam_max_segment_length` | A | float | mm | 0.15.. |  |
| Scarf joint on inner perimeters (Scarf joint sui perimetri interni) | `scarf_seam_on_inner_perimeters` | A | bool |  |  |  |
| External perimeters first (Perimetri esterni per primi) | `external_perimeters_first` | E | bool |  |  |  |
| Fill gaps (Riempi spazi) | `gap_fill_enabled` | A | bool |  |  |  |
| Perimeter generator (Generatore di perimetri) | `perimeter_generator` | A | enum |  | classic, arachne |  |

#### Fuzzy skin (experimental) (Superficie crespa (sperimentale))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Fuzzy Skin (Superficie Crespa) | `fuzzy_skin` | S | enum |  | none, external, all |  |
| Fuzzy skin thickness (Spessore superficie crespa) | `fuzzy_skin_thickness` | A | float | mm | 0.. |  |
| Fuzzy skin point distance (Distanza punti superficie crespa) | `fuzzy_skin_point_dist` | A | float | mm | 0.. |  |

#### Only one perimeter (Un solo perimetro)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Single perimeter on top surfaces (Singolo perimetro sulle superfici superiori) | `top_one_perimeter_type` | E | enum |  | none, top, topmost |  |
| Only one perimeter on first layer (Solo un perimetro sul primo layer) | `only_one_perimeter_first_layer` | E | bool |  |  |  |

### Infill (Riempimento)

#### Infill (Riempimento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Fill density (Densità riempimento) | `fill_density` | S | percent | % | 0..100 |  |
| Fill pattern (Trama riempimento) | `fill_pattern` | S | enum |  | rectilinear, alignedrectilinear, grid, triangles, stars, cubic, line, concentric, honeycomb, 3dhoneycomb, gyroid, hilbertcurve, archimedeanchords, octagramspiral, adaptivecubic, supportcubic, lightning, zigzag |  |
| Length of the infill anchor (Lunghezza dell'ancoraggio del riempimento) | `infill_anchor` | A | float_or_percent | mm or % |  |  |
| Maximum length of the infill anchor (Lunghezza massima dell'ancoraggio del riempimento) | `infill_anchor_max` | A | float_or_percent | mm or % |  |  |
| Top fill pattern (Trama riempimento superiore) | `top_fill_pattern` | S | enum |  | rectilinear, monotonic, monotoniclines, alignedrectilinear, concentric, hilbertcurve, archimedeanchords, octagramspiral |  |
| Bottom fill pattern (Trama riempimento inferiore) | `bottom_fill_pattern` | S | enum |  | rectilinear, monotonic, monotoniclines, alignedrectilinear, concentric, hilbertcurve, archimedeanchords, octagramspiral |  |

#### Ironing (Stiratura)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable ironing (Attiva stiratura) | `ironing` | A | bool |  |  |  |
| Ironing Type (Tipo di stiratura) | `ironing_type` | A | enum |  | top, topmost, solid |  |
| Flow rate (Flusso) | `ironing_flowrate` | E | percent | % | 0.. |  |
| Spacing between ironing passes (Spaziatura tra i passaggi di stiratura) | `ironing_spacing` | E | float | mm | 0.. |  |

#### Reducing printing time (Riduzione tempo di stampa)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Automatic infill combination (Combinazione di riempimento automatica) | `automatic_infill_combination` | A | bool |  |  |  |
| Automatic infill combination - Max layer height (Combinazione di riempimento automatica - Altezza massima del layer) | `automatic_infill_combination_max_layer_height` | A | float_or_percent |  |  |  |
| Combine infill every (Combina riempimento ogni) | `infill_every_layers` | A | int | layers | 1.. |  |

#### Advanced (Avanzate)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Solid infill every (Riempimento solido ogni) | `solid_infill_every_layers` | E | int | layers | 0.. |  |
| Fill angle (Angolo riempimento) | `fill_angle` | A | float | ° | 0..360 |  |
| Solid infill threshold area (Area soglia riempimento solido) | `solid_infill_below_area` | E | float | mm² | 0.. |  |
| Bridging angle (Angolo Bridge) | `bridge_angle` | A | float | ° | 0.. |  |
| Only retract when crossing perimeters (Retrai solo se si attraversa un perimetro) | `only_retract_when_crossing_perimeters` | E | bool |  |  |  |
| Infill before perimeters (Riempimento prima dei perimetri) | `infill_first` | E | bool |  |  |  |

### Skirt and brim (Skirt e brim)

#### Skirt

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Loops (minimum) (Giri (minimo)) | `skirts` | A | int |  | 0.. |  |
| Distance from brim/object (Distanza da brim/oggetto) | `skirt_distance` | S | float | mm | 0.. |  |
| Skirt height (Altezza skirt) | `skirt_height` | A | int | layers |  |  |
| Draft shield (Scudo di protezione) | `draft_shield` | A | enum |  | disabled, limited, enabled |  |
| Minimal filament extrusion length (Lunghezza di estrusione minima del filamento) | `min_skirt_length` | E | float | mm | 0.. |  |

#### Brim

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Brim type (Tipo di brim) | `brim_type` | S | enum |  | no_brim, outer_only, inner_only, outer_and_inner |  |
| Brim width (Larghezza brim) | `brim_width` | S | float | mm | 0..200 |  |
| Brim separation gap (Spazio di separazione Brim) | `brim_separation` | A | float | mm | 0.. |  |

### Support material (Materiale di supporto)

#### Support material (Materiale di supporto)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Generate support material (Genera materiale di supporto) | `support_material` | S | bool |  |  |  |
| Auto generated supports (Supporti generati automaticamente) | `support_material_auto` | S | bool |  |  |  |
| Overhang threshold (Soglia sporgenza) | `support_material_threshold` | A | int | ° | 0..90 |  |
| Enforce support for the first (Esegui il supporto per i primi) | `support_material_enforce_layers` | E | int | layers | 0.. |  |
| First layer density (Densità primo layer) | `raft_first_layer_density` | E | percent | % | 10..100 |  |
| First layer expansion (Espansione del primo layer) | `raft_first_layer_expansion` | E | float | mm | 0.. |  |

#### Raft

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Raft layers (Layer raft) | `raft_layers` | A | int | layers | 0.. |  |
| Raft contact Z distance (Distanza di contatto Z Raft) | `raft_contact_distance` | A | float | mm | 0.. |  |
| Raft expansion (Espansione del raft) | `raft_expansion` | E | float | mm | 0.. |  |

#### Options for support material and raft (Opzioni per materiale di supporto e raft)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Style (Stile) | `support_material_style` | A | enum |  | grid, snug, organic |  |
| Top contact Z distance (Distanza di contatto Z superiore) | `support_material_contact_distance` | A | float | mm |  |  |
| Bottom contact Z distance (Distanza di contatto Z inferiore) | `support_material_bottom_contact_distance` | A | float | mm |  |  |
| Pattern (Trama) | `support_material_pattern` | A | enum |  | rectilinear, rectilinear-grid, honeycomb |  |
| With sheath around the support (Con guaina attorno al supporto) | `support_material_with_sheath` | E | bool |  |  |  |
| Pattern spacing (Spaziatura trama) | `support_material_spacing` | A | float | mm | 0.. |  |
| Pattern angle (Angolo trama) | `support_material_angle` | E | float | ° | 0..359 |  |
| Closing radius (Raggio di chiusura) | `support_material_closing_radius` | A | float | mm | 0.. |  |
| Top interface layers (Layer superiori di interfaccia ) | `support_material_interface_layers` | A | int | layers | 0.. |  |
| Bottom interface layers (Layer inferiori di interfaccia ) | `support_material_bottom_interface_layers` | A | int | layers | -1.. |  |
| Interface pattern (Trama interfaccia) | `support_material_interface_pattern` | A | enum |  | auto, rectilinear, concentric |  |
| Interface pattern spacing (Spaziatura trama interfaccia) | `support_material_interface_spacing` | A | float | mm | 0.. |  |
| Interface loops (Giri interfaccia) | `support_material_interface_contact_loops` | E | bool |  |  |  |
| Support on build plate only (Supporti solo dal piano di stampa) | `support_material_buildplate_only` | S | bool |  |  |  |
| XY separation between an object and its support (Separazione XY tra un oggetto e il suo supporto) | `support_material_xy_spacing` | A | float_or_percent | mm or % | 0.. |  |
| Don't support bridges (Non supportare i ponti) | `dont_support_bridges` | A | bool |  |  |  |
| Synchronize with object layers (Sincronizza con i layer dell'oggetto) | `support_material_synchronize_layers` | E | bool |  |  |  |

#### Organic supports (Supporti organici)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Maximum Branch Angle (Angolo massimo delle ramificazioni) | `support_tree_angle` | A | float | ° | 0..85 |  |
| Preferred Branch Angle (Angolo di ramificazione preferito) | `support_tree_angle_slow` | A | float | ° | 10..85 |  |
| Branch Diameter (Diametro Ramificazione) | `support_tree_branch_diameter` | A | float | mm | 0.1..100 |  |
| Branch Diameter Angle (Angolo del diametro della ramificazione) | `support_tree_branch_diameter_angle` | A | float | ° | 0..15 |  |
| Branch Diameter with double walls (Diametro Ramificazione con pareti doppie) | `support_tree_branch_diameter_double_wall` | A | float | mm | 0..100 |  |
| Tip Diameter (Diametro della punta) | `support_tree_tip_diameter` | A | float | mm | 0.1..100 |  |
| Branch Distance (Distanza Ramificazioni) | `support_tree_branch_distance` | A | float |  |  |  |
| Branch Density (Densità Ramificazioni) | `support_tree_top_rate` | A | percent | % | 5.. |  |

### Speed (Velocità)

#### Speed for print moves (Velocità per i movimenti di stampa)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Perimeters (Perimetri) | `perimeter_speed` | A | float | mm/s | 0.. |  |
| Small perimeters (Perimetri piccoli) | `small_perimeter_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| External perimeters (Perimetri esterni) | `external_perimeter_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Infill (Riempimento) | `infill_speed` | A | float | mm/s | 0.. |  |
| Solid infill (Riempimento solido) | `solid_infill_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Top solid infill (Riempimento solido superiore) | `top_solid_infill_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Support material (Materiale di supporto) | `support_material_speed` | A | float | mm/s | 0.. |  |
| Support material interface (Interfaccia materiale di supporto) | `support_material_interface_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Bridges (Bridge) | `bridge_speed` | A | float | mm/s | 0.. |  |
| Over bridges (Sopra i ponteggi) | `over_bridge_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Gap fill (Riempimento spazi) | `gap_fill_speed` | A | float | mm/s | 0.. |  |
| Ironing (Stiratura) | `ironing_speed` | A | float | mm/s | 0.. |  |

#### Dynamic overhang speed (Velocità dinamica sporgenza)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable dynamic overhang speeds (Abilita velocità dinamiche di sporgenza) | `enable_dynamic_overhang_speeds` | E | bool |  |  |  |
| speed for 0% overlap (bridge) (velocità per lo 0% di sovrapposizione) | `overhang_speed_0` | E | float_or_percent | mm/s or % | 0.. |  |
| speed for 25% overlap (velocità per il 25% di sovrapposizione) | `overhang_speed_1` | E | float_or_percent | mm/s or % | 0.. |  |
| speed for 50% overlap (velocità per il 50% di sovrapposizione) | `overhang_speed_2` | E | float_or_percent | mm/s or % | 0.. |  |
| speed for 75% overlap (velocità per il 75% di sovrapposizione) | `overhang_speed_3` | E | float_or_percent | mm/s or % | 0.. |  |

#### Speed for non-print moves (Velocità per i movimenti non di stampa)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Travel (Spostamento) | `travel_speed` | A | float | mm/s | 1.. |  |
| Z travel (Spostamento Z) | `travel_speed_z` | A | float | mm/s | 0.. |  |

#### Modifiers (Modificatori)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| First layer speed (Velocità del primo layer) | `first_layer_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| First layer solid infill speed (Velocità del primo layer di riempimento solido) | `first_layer_infill_speed` | A | float_or_percent | mm/s or % | 0.. |  |
| Speed of object first layer over raft interface (Velocità del primo layer dell'oggetto sull'interfaccia del raft) | `first_layer_speed_over_raft` | A | float_or_percent | mm/s or % | 0.. |  |

#### Acceleration control (advanced) (Controllo Accelerazione (avanzato))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| External perimeters (Perimetri esterni) | `external_perimeter_acceleration` | E | float | mm/s² |  |  |
| Perimeters (Perimetri) | `perimeter_acceleration` | E | float | mm/s² |  |  |
| Top solid infill (Riempimento solido superiore) | `top_solid_infill_acceleration` | E | float | mm/s² | 0.. |  |
| Solid infill (Riempimento solido) | `solid_infill_acceleration` | E | float | mm/s² | 0.. |  |
| Infill (Riempimento) | `infill_acceleration` | E | float | mm/s² | 0.. |  |
| Bridge | `bridge_acceleration` | E | float | mm/s² | 0.. |  |
| First layer (Primo layer) | `first_layer_acceleration` | E | float | mm/s² | 0.. |  |
| First object layer over raft interface (Primo layer dell'oggetto sopra l'interfaccia raft) | `first_layer_acceleration_over_raft` | E | float | mm/s² | 0.. |  |
| Wipe tower (Torre di pulitura) | `wipe_tower_acceleration` | E | float | mm/s² | 0.. |  |
| Travel (Spostamento) | `travel_acceleration` | E | float | mm/s² | 0.. |  |
| Travel short distance acceleration (Accelerazione su spostamenti brevi) | `travel_short_distance_acceleration` | E | float | mm/s² | 0.. |  |
| Default (Predefinito) | `default_acceleration` | E | float | mm/s² | 0.. |  |

#### Autospeed (advanced) (Autovelocità (avanzato))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Max print speed (Massima velocità di stampa) | `max_print_speed` | E | float | mm/s | 1.. |  |
| Max volumetric speed (Massima velocità volumetrica) | `max_volumetric_speed` | E | float | mm³/s | 0.. |  |

#### Pressure equalizer (experimental) (Equalizzatore di pressione (sperimentale))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Max volumetric slope positive (Massima pendenza volumetrica positiva) | `max_volumetric_extrusion_rate_slope_positive` | E | float | mm³/s² | 0.. |  |
| Max volumetric slope negative (Massima pendenza volumetrica negativa) | `max_volumetric_extrusion_rate_slope_negative` | E | float | mm³/s² | 0.. |  |

### Multiple Extruders (Estrusori multipli)

#### Extruders (Estrusori)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Perimeter extruder (Estrusore perimetro) | `perimeter_extruder` | A | int |  | 1.. |  |
| Infill extruder (Estrusore riempimento) | `infill_extruder` | A | int |  | 1.. |  |
| Solid infill extruder (Estrusore riempimento solido) | `solid_infill_extruder` | A | int |  | 1.. |  |
| Support material/raft/skirt extruder (Estrusore materiale di supporto/raft/skirt) | `support_material_extruder` | A | int |  | 0.. |  |
| Support material/raft interface extruder (Estrusore interfaccia supporto/raft) | `support_material_interface_extruder` | A | int |  | 0.. |  |
| Wipe tower extruder (Estrusore torre di pulitura) | `wipe_tower_extruder` | A | int |  | 0.. |  |
| Bed temperature by extruder (Temperatura del piano per estrusore) | `bed_temperature_extruder` | A | int |  | 0.. |  |

#### Ooze prevention (Prevenzione fuoriuscite)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable (Abilita) | `ooze_prevention` | E | bool |  |  |  |
| Temperature variation (Variazione di temperatura) | `standby_temperature_delta` | E | int | ∆°C | -1500..1500 |  |

#### Wipe tower (Torre di pulitura)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable (Abilita) | `wipe_tower` | A | bool |  |  |  |
| Width (Larghezza) | `wipe_tower_width` | A | float | mm |  |  |
| Wipe tower brim width (Larghezza brim torre di pulitura) | `wipe_tower_brim_width` | A | float | mm | 0.. |  |
| Maximal bridging distance (Distanza massima bridging) | `wipe_tower_bridging` | A | float | mm |  |  |
| Stabilization cone apex angle (Angolo del cono di stabilizzazione) | `wipe_tower_cone_angle` | A | float | ° | 0..90 |  |
| Wipe tower purge lines spacing (Spaziatura delle linee di spurgo della torre di pulitura) | `wipe_tower_extra_spacing` | E | percent | % | 100..300 |  |
| Extra flow for purging (Flusso extra per lo spurgo) | `wipe_tower_extra_flow` | E | percent | % | 100..300 |  |
| No sparse layers (EXPERIMENTAL) (Nessun layer sparso (SPERIMENTALE)) | `wipe_tower_no_sparse_layers` | A | bool |  |  |  |
| Prime all printing extruders (Prepara tutti gli estrusori di stampa) | `single_extruder_multi_material_priming` | A | bool |  |  |  |

#### Advanced (Avanzate)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Toolchange ordering (Ordine del cambio strumenti) | `toolchange_ordering` | A | enum |  | optimized, cyclic |  |
| Interface shells (Pareti interfaccia) | `interface_shells` | E | bool |  |  |  |
| Maximum width of a segmented region (Larghezza massima di una regione segmentata) | `mmu_segmented_region_max_width` | E | float | mm (zero to disable) | 0.. |  |
| Interlocking depth of a segmented region (Profondità di incastro di una regione segmentata) | `mmu_segmented_region_interlocking_depth` | E | float | mm (zero to disable) | 0.. |  |
| Use beam interlocking (Usa barre a incastro) | `interlocking_beam` | A | bool |  |  |  |
| Interlocking beam width (Larghezza delle barre ad incastro) | `interlocking_beam_width` | A | float | mm | 0.1.. |  |
| Interlocking direction (Direzione dell'incastro) | `interlocking_orientation` | A | float | ° | 0..360 |  |
| Interlocking beam layers (Strati di barre ad incastro) | `interlocking_beam_layer_count` | A | int |  | 1.. |  |
| Interlocking depth (Profondità di incastro) | `interlocking_depth` | A | int |  | 1.. |  |
| Interlocking boundary avoidance (Evitare i confini con incastri) | `interlocking_boundary_avoidance` | A | int |  | 0.. |  |

### Advanced (Avanzate)

#### Extrusion width (Larghezza estrusione)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Default extrusion width (Larghezza estrusione predefinita) | `extrusion_width` | A | float_or_percent | mm or % | 0..1000 |  |
| First layer (Primo layer) | `first_layer_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Perimeters (Perimetri) | `perimeter_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| External perimeters (Perimetri esterni) | `external_perimeter_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Infill (Riempimento) | `infill_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Solid infill (Riempimento solido) | `solid_infill_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Top solid infill (Riempimento solido superiore) | `top_infill_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Support material (Materiale di supporto) | `support_material_extrusion_width` | A | float_or_percent | mm or % | 0.. |  |
| Automatic extrusion widths calculation (Calcolo automatico della larghezza di estrusione) | `automatic_extrusion_widths` | A | bool |  |  |  |

#### Overlap (Sovrapposizione)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Infill/perimeters overlap (Sovrapposizione riempimento/perimetri) | `infill_overlap` | E | float_or_percent | mm or % |  |  |

#### Flow (Flusso)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Bridge flow ratio (Rapporto flusso Bridge) | `bridge_flow_ratio` | A | float |  | 0..2 |  |

#### Slicing

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Slice gap closing radius (Gap closing radius per slicing) | `slice_closing_radius` | A | float | mm | 0.. |  |
| Slicing Mode (Modalità di Slicing) | `slicing_mode` | A | enum |  | regular, even_odd, close_holes |  |
| Slice resolution (Risoluzione slice) | `resolution` | E | float | mm | 0.. |  |
| G-code resolution (Risoluzione G-code) | `gcode_resolution` | E | float | mm | 0.. |  |
| Arc fitting (Raccordo ad arco) | `arc_fitting` | A | enum |  | disabled, emit_center |  |
| XY Size Compensation (Compensazione dimensione XY) | `xy_size_compensation` | E | float | mm |  |  |
| Elephant foot compensation (Compensazione zampa d'elefante) | `elefant_foot_compensation` | A | float | mm | 0.. |  |

#### Arachne perimeter generator (Generatore perimetri Arachne)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Perimeter transitioning threshold angle (Angolo di soglia di transizione del perimetro) | `wall_transition_angle` | E | float | ° | 1..59 |  |
| Perimeter transitioning filter margin (Margine del filtro di transizione del perimetro) | `wall_transition_filter_deviation` | E | float_or_percent | mm or % | 0.. |  |
| Perimeter transition length (Lunghezza transizione perimetro) | `wall_transition_length` | E | float_or_percent | mm or % | 0.. |  |
| Perimeter distribution count (Conteggio della distribuzione dei perimetri) | `wall_distribution_count` | E | int |  | 1.. |  |
| Minimum perimeter width (Larghezza minima perimetri) | `min_bead_width` | E | float_or_percent | mm or % | 0.. |  |
| Minimum feature size (Dimensione minima della caratteristica) | `min_feature_size` | E | float_or_percent | mm or % | 0.. |  |

#### Custom parameters (Parametri personalizzati)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Custom print parameters (Parametri di stampa personalizzati) | `custom_parameters_print` | E | string |  |  |  |

### Output options (Opzioni output)

#### Sequential printing (Stampa sequenziale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Complete individual objects (Completa singoli oggetti) | `complete_objects` | A | bool |  |  |  |

#### Output file (File di output)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Verbose G-code (G-code verboso) | `gcode_comments` | E | bool |  |  |  |
| Label objects (Etichetta oggetti) | `gcode_label_objects` | A | enum |  | disabled, octoprint, firmware |  |
| Output filename format (Formato del file di output) | `output_filename_format` | E | string |  |  |  |

#### Other (Altro)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| G-code substitutions (Sostituzioni G-code) | `gcode_substitutions` | E | strings |  |  | dialog/custom widget |

### Notes (Note)

#### Notes (Note)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Configuration notes (Note di configurazione) | `notes` | A | string |  |  |  |

### Dependencies (Dipendenze)

#### Profile dependencies (Dipendenze profilo)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Compatible printers (Stampanti compatibili) | `compatible_printers` | A | strings |  |  | dialog/custom widget |
| Compatible printers condition (Condizioni di stampante compatibile) | `compatible_printers_condition` | E | string |  |  |  |

## Filament Settings (Impostazioni Filamento)

### Filament (Filamento)

#### Filament (Filamento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Color (Colore) | `filament_colour` | S | strings |  |  |  |
| Diameter (Diametro) | `filament_diameter` | S | floats | mm | 0.. |  |
| Extrusion multiplier (Moltiplicatore estrusione) | `extrusion_multiplier` | A | floats |  | ..2 |  |
| Density (Densità) | `filament_density` | S | floats | g/cm³ | 0.. |  |
| Cost (Costo) | `filament_cost` | S | floats | money/kg | 0.. |  |
| Spool weight (Peso bobina) | `filament_spool_weight` | S | floats | g | 0.. |  |

#### Temperature (Temperatura)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Idle temperature (Temperatura a riposo) | `idle_temperature` | S | ints | °C | 0..1500 | override checkbox |
| Nozzle (Ugello): First layer (Primo layer) | `first_layer_temperature` | S | ints | °C | 0..1500 |  |
| Nozzle (Ugello): Other layers (Altri layer) | `temperature` | S | ints | °C | 0..1500 |  |
| Bed (Piano): First layer (Primo layer) | `first_layer_bed_temperature` | S | ints | °C | ..300 |  |
| Bed (Piano): Other layers (Altri layer) | `bed_temperature` | S | ints | °C | 0..300 |  |
| Chamber (Camera): Nominal (Nominale) | `chamber_temperature` | E | ints | °C | 0..1000 |  |
| Chamber (Camera): Minimal (Minima) | `chamber_minimal_temperature` | E | ints | °C | 0..1000 |  |

### Cooling (Raffreddamento)

#### Enable (Abilita)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Keep fan always on (Mantieni la ventola sempre accesa) | `fan_always_on` | S | bools |  |  |  |
| Enable auto cooling (Abilita raffreddamento automatico) | `cooling` | S | bools |  |  |  |
| Cooling slowdown logic (Logica di rallentamento per il raffreddamento) | `cooling_slowdown_logic` | S | enums |  | uniform_cooling, consistent_surface |  |
| Perimeter transition distance (Distanza di transizione del perimetro) | `cooling_perimeter_transition_distance` | S | floats | mm | 0.. |  |

#### Fan settings (Impostazioni ventola)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Fan speed (Velocità ventola): Min (Minimo) | `min_fan_speed` | E | ints | % | 0..100 |  |
| Fan speed (Velocità ventola): Max (Massimo) | `max_fan_speed` | E | ints | % | 0..100 |  |
| Bridges fan speed (Velocità ventola Bridge) | `bridge_fan_speed` | E | ints | % | 0..100 |  |
| Disable fan for the first (Disattiva ventola per i primi) | `disable_fan_first_layers` | E | ints | layers | 0..1000 |  |
| Full fan speed at layer (Velocità massima della ventola dal layer) | `full_fan_speed_layer` | E | ints |  | 0..1000 |  |

#### Dynamic fan speeds (Velocità dinamiche della ventola)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable dynamic fan speeds (Abilita la velocità dinamica della ventola) | `enable_dynamic_fan_speeds` | E | bools |  |  |  |
| speed for 0% overlap (bridge) (velocità per lo 0% di sovrapposizione) | `overhang_fan_speed_0` | E | ints | % | 0..100 |  |
| speed for 25% overlap (velocità per il 25% di sovrapposizione) | `overhang_fan_speed_1` | E | ints | % | 0..100 |  |
| speed for 50% overlap (velocità per il 50% di sovrapposizione) | `overhang_fan_speed_2` | E | ints | % | 0..100 |  |
| speed for 75% overlap (velocità per il 75% di sovrapposizione) | `overhang_fan_speed_3` | E | ints | % | 0..100 |  |

#### Cooling thresholds (Soglie di raffreddamento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable fan if layer print time is below (Attiva ventola se il tempo di stampa del layer è inferiore a) | `fan_below_layer_time` | E | ints | approximate seconds | 0..1000 |  |
| Slow down if layer print time is below (Rallenta se il tempo di stampa del layer è inferiore a) | `slowdown_below_layer_time` | E | ints | approximate seconds | 0..1000 |  |
| Min print speed (Velocità minima di stampa) | `min_print_speed` | E | floats | mm/s | 0.. |  |

### Advanced (Avanzate)

#### Filament properties (Proprietà filamento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Filament type (Tipo filamento) | `filament_type` | A | strings |  |  |  |
| Soluble material (Materiale solubile) | `filament_soluble` | A | bools |  |  |  |
| Abrasive material (Materiale abrasivo) | `filament_abrasive` | E | bools |  |  |  |

#### Print speed override (Scavalca velocità di stampa)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Max volumetric speed (Massima velocità volumetrica) | `filament_max_volumetric_speed` | A | floats | mm³/s | 0.. |  |
| Max non-crossing infill speed (Velocità massima di riempimento non incrociato) | `filament_infill_max_speed` | A | floats | mm/s | 0.. |  |
| Max crossing infill speed (Velocità massima su incrocio riempimento) | `filament_infill_max_crossing_speed` | A | floats | mm/s | 0.. |  |

#### Shrinkage compensation (Compensazione del restringimento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Shrinkage compensation XY (Compensazione del restringimento XY) | `filament_shrinkage_compensation_xy` | A | percents | % | -10..10 |  |
| Shrinkage compensation Z (Compensazione del restringimento Z) | `filament_shrinkage_compensation_z` | A | percents | % | -10..10 |  |

#### Wipe tower parameters (Parametri torre di pulitura)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Minimal purge on wipe tower (Spurgo minimo sulla torre di pulitura) | `filament_minimal_purge_on_wipe_tower` | E | floats | mm³ | 0.. |  |

#### Toolchange parameters with single extruder MM printers (Parametri di cambio strumento per stampanti MM con estrusore singolo)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Loading speed at the start (Velocità iniziale di caricamento) | `filament_loading_speed_start` | E | floats | mm/s | 0.. |  |
| Loading speed (Velocità di caricamento) | `filament_loading_speed` | E | floats | mm/s | 0.. |  |
| Unloading speed at the start (Velocità iniziale di scaricamento) | `filament_unloading_speed_start` | E | floats | mm/s | 0.. |  |
| Unloading speed (Velocità di scaricamento) | `filament_unloading_speed` | E | floats | mm/s | 0.. |  |
| Filament load time (Durata caricamento filamento) | `filament_load_time` | E | floats | s | 0.. |  |
| Filament unload time (Durata scaricamento filamento) | `filament_unload_time` | E | floats | s | 0.. |  |
| Delay after unloading (Ritardo dopo lo scarico) | `filament_toolchange_delay` | E | floats | s | 0.. |  |
| Number of cooling moves (Numero di movimenti di raffreddamento) | `filament_cooling_moves` | E | ints |  | ..20 |  |
| Speed of the first cooling move (Velocità del primo movimento di raffreddamento) | `filament_cooling_initial_speed` | E | floats | mm/s | 0.. |  |
| Speed of the last cooling move (Velocità dell'ultimo movimento di raffreddamento) | `filament_cooling_final_speed` | E | floats | mm/s | 0.. |  |
| Stamping loading speed (Velocità di caricamento stampaggio) | `filament_stamping_loading_speed` | E | floats | mm/s | 0.. |  |
| Stamping distance measured from the center of the cooling tube (Distanza di stampaggio misurata dal centro del tubo di raffreddamento) | `filament_stamping_distance` | E | floats | mm | 0.. |  |
| Purge volume multiplier (Moltiplicatore del volume di spurgo) | `filament_purge_multiplier` | E | percents | % | 0.. |  |
| Ramming parameters (Parametri del ramming) | `filament_ramming_parameters` | E | strings |  |  | dialog/custom widget |

#### Toolchange parameters with multi extruder MM printers (Parametri di cambio strumento con stampanti MM multiestrusore)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Enable ramming for multitool setups (Abilita ramming per configurazioni multitool) | `filament_multitool_ramming` | E | bools |  |  |  |
| Multitool ramming volume (Volume ramming multitool) | `filament_multitool_ramming_volume` | E | floats | mm³ | 0.. |  |
| Multitool ramming flow (Flusso ramming multitool) | `filament_multitool_ramming_flow` | E | floats | mm³/s | 0.. |  |

#### Flush parameters (experimental) (Parametri di scarico (sperimentale))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Flush volume (Volume di scarico) | `filament_flush_volume` | E | floats | mm³ | 0.. |  |
| Flush speed (Velocità di scarico) | `filament_flush_speed` | E | floats | mm/s | 0.. |  |

### Filament Overrides (Sovrascrittura filamento)

#### Travel lift (Spostamento sollevamento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Lift height (Altezza sollevamento) | `filament_retract_lift` | S | floats | mm |  | override checkbox |
| Use ramping lift (Usa sollevamento rampa) | `filament_travel_ramping_lift` | A | bools |  |  | override checkbox |
| Maximum ramping lift (Sollevamento massimo in rampa) | `filament_travel_max_lift` | A | floats | mm |  | override checkbox |
| Ramping slope angle (Angolo di pendenza della rampa) | `filament_travel_slope` | A | floats | ° |  | override checkbox |
| Steeper ramp before obstacles (Rampa più ripida prima degli ostacoli) | `filament_travel_lift_before_obstacle` | E | bools |  |  | override checkbox |
| Only lift Z above (Solleva Z solo  al di sopra) | `filament_retract_lift_above` | A | floats | mm |  | override checkbox |
| Only lift Z below (Solleva Z solo  al di sotto) | `filament_retract_lift_below` | A | floats | mm |  | override checkbox |

#### Retraction (Retrazione)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Retraction length (Lunghezza retrazione) | `filament_retract_length` | S | floats | mm (zero to disable) |  | override checkbox |
| Retraction Speed (Velocità di retrazione) | `filament_retract_speed` | A | floats | mm/s |  | override checkbox |
| Deretraction Speed (Velocità di deretrazione) | `filament_deretract_speed` | A | floats | mm/s |  | override checkbox |
| Deretraction extra length (Lunghezza deretrazione aggiuntiva) | `filament_retract_restart_extra` | A | floats | mm |  | override checkbox |
| Minimum travel after retraction (Spostamento minimo dopo una retrazione) | `filament_retract_before_travel` | A | floats | mm |  | override checkbox |
| Retract on layer change (Retrai al cambio layer) | `filament_retract_layer_change` | A | bools |  |  | override checkbox |
| Wipe while retracting (Pulisci durante la retrazione) | `filament_wipe` | A | bools |  |  | override checkbox |
| Retract amount before wipe (Retrai la quantità prima di pulire) | `filament_retract_before_wipe` | A | percents | % |  | override checkbox |

#### Retraction when tool is disabled

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Length (Lunghezza) | `filament_retract_length_toolchange` | E | floats | mm (zero to disable) |  | override checkbox |
| Extra length on restart (Lunghezza extra in ripresa) | `filament_retract_restart_extra_toolchange` | E | floats | mm |  | override checkbox |

#### Seams (Giunzioni)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Seam gap distance (Distanza tra le giunzioni) | `filament_seam_gap_distance` | A | floats_or_percents | mm or % |  | override checkbox |

### Custom G-code (G-code personalizzato)

#### Start G-code (G-code iniziale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Start G-code (G-code iniziale) | `start_filament_gcode` | E | strings |  |  |  |

#### End G-code (G-code finale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| End G-code (G-code finale) | `end_filament_gcode` | E | strings |  |  |  |

#### Custom parameters (Parametri personalizzati)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Custom filament parameters (Parametri personalizzati del filamento) | `custom_parameters_filament` | E | strings |  |  |  |

### Notes (Note)

#### Notes (Note)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Filament notes (Note filamento) | `filament_notes` | A | strings |  |  |  |

### Dependencies (Dipendenze)

#### Profile dependencies (Dipendenze profilo)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Compatible printers (Stampanti compatibili) | `compatible_printers` | A | strings |  |  | dialog/custom widget |
| Compatible printers condition (Condizioni di stampante compatibile) | `compatible_printers_condition` | E | string |  |  |  |
| Compatible print profiles (Profili di stampa compatibili) | `compatible_prints` | A | strings |  |  | dialog/custom widget |
| Compatible print profiles condition (Condizioni profili di stampa compatibili) | `compatible_prints_condition` | E | string |  |  |  |

## Printer Settings

### General (Generale)

#### Size and coordinates (Dimensione e coordinate)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Bed shape (Forma piano) | `bed_shape` | A | points |  |  | dialog/custom widget |
| Max print height (Altezza massima di stampa) | `max_print_height` | A | float | mm | 0..1200 |  |
| Z offset (Offset Z) | `z_offset` | A | float | mm |  |  |

#### Capabilities (Caratteristiche)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Extruders (Estrusori) | `extruders_count` | E | int |  | 1..256 | GUI only, not a config key |
| Single Extruder Multi Material (Estrusore singolo Multi Material) | `single_extruder_multi_material` | E | bool |  |  |  |

#### Firmware

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| G-code flavor (Formato G-code) | `gcode_flavor` | E | enum |  | reprap, reprapfirmware, repetier, teacup, makerware, marlin, marlin2, klipper, sailfish, mach3, machinekit, smoothie, no-extrusion |  |
| G-code thumbnails (Miniature G-code) | `thumbnails` | E | string |  |  |  |
| Supports stealth mode (Supporto modalità silenziosa) | `silent_mode` | E | bool |  |  |  |
| Supports remaining times (Supporto Tempo residuo) | `remaining_times` | E | bool |  |  |  |

#### Advanced (Avanzate)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Use relative E distances (Usa distanze E relative) | `use_relative_e_distances` | E | bool |  |  |  |
| Use firmware retraction (Usa retrazione firmware) | `use_firmware_retraction` | E | bool |  |  |  |
| Use volumetric E (Utilizza E volumetrico) | `use_volumetric_e` | E | bool |  |  |  |
| Enable variable layer height feature (Abilita layer ad altezza variabile) | `variable_layer_height` | E | bool |  |  |  |
| Prefer clockwise movements (Preferire i movimenti in senso orario) | `prefer_clockwise_movements` | E | bool |  |  |  |

#### Sequential printing limits (Limiti della stampa sequenziale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Radius (Raggio) | `extruder_clearance_radius` | E | float | mm | 0.. |  |
| Height (Altezza) | `extruder_clearance_height` | E | float | mm | 0.. |  |

### Custom G-code (G-code personalizzato)

#### Start G-code (G-code iniziale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Start G-code (G-code iniziale) | `start_gcode` | E | string |  |  |  |

#### Start G-Code options (Opzioni G-code iniziale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Emit temperature commands automatically (Emissione automatica di comandi di temperatura) | `autoemit_temperature_commands` | E | bool |  |  |  |

#### End G-code (G-code finale)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| End G-code (G-code finale) | `end_gcode` | E | string |  |  |  |

#### Before layer change G-code (G-code prima del cambio layer)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Before layer change G-code (G-code prima del cambio layer) | `before_layer_gcode` | E | string |  |  |  |

#### After layer change G-code (G-code dopo il cambio layer)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| After layer change G-code (G-code dopo il cambio layer) | `layer_gcode` | E | string |  |  |  |

#### Tool change G-code (G-code cambio strumento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Tool change G-code (G-code cambio strumento) | `toolchange_gcode` | E | string |  |  |  |

#### Between objects G-code (for sequential printing) (G-code tra gli oggetti (per stampa sequenziale))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Between objects G-code (G-code tra gli oggetti) | `between_objects_gcode` | E | string |  |  |  |

#### Color Change G-code (G-code cambio colore)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Color change G-code (G-code cambio colore) | `color_change_gcode` | E | string |  |  |  |

#### Pause Print G-code (G-code Pausa Stampa)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Pause Print G-code (G-code Pausa Stampa) | `pause_print_gcode` | E | string |  |  |  |

#### Template Custom G-code (Template G-code personalizzato)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Custom G-code (G-code personalizzato) | `template_custom_gcode` | E | string |  |  |  |

#### Custom parameters (Parametri personalizzati)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Custom printer parameters (Parametri stampante personalizzati) | `custom_parameters_printer` | E | string |  |  |  |

### Extruder 1..N (Estrusore N)

#### Size (Dimensioni)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Nozzle diameter (Diametro ugello) | `nozzle_diameter` | S | floats | mm |  | per extruder |
| High flow nozzle (Ugello ad alto flusso) | `nozzle_high_flow` | E | bools |  |  | per extruder |

#### Preview (Anteprima)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Extruder Color (Colore estrusore) | `extruder_colour` | S | strings |  |  | per extruder |

#### Layer height limits (Limiti altezza layer)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Min (Minimo) | `min_layer_height` | A | floats | mm | 0.. | per extruder |
| Max (Massimo) | `max_layer_height` | A | floats | mm | 0.. | per extruder |

#### Position (for multi-extruder printers) (Posizione (per stampanti multi-estrusore))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Extruder offset (Offset estrusore) | `extruder_offset` | A | points | mm |  | per extruder |

#### Travel lift (Spostamento sollevamento)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Lift height (Altezza sollevamento) | `retract_lift` | S | floats | mm | 0.. | per extruder |
| Use ramping lift (Usa sollevamento rampa) | `travel_ramping_lift` | A | bools |  |  | per extruder |
| Maximum ramping lift (Sollevamento massimo in rampa) | `travel_max_lift` | A | floats | mm | 0.. | per extruder |
| Ramping slope angle (Angolo di pendenza della rampa) | `travel_slope` | A | floats | ° | 0..90 | per extruder |
| Steeper ramp before obstacles (Rampa più ripida prima degli ostacoli) | `travel_lift_before_obstacle` | E | bools |  |  | per extruder |
| Only lift (Solleva soltanto): Above Z (Z Sopra) | `retract_lift_above` | A | floats | mm |  | per extruder |
| Only lift (Solleva soltanto): Below Z (Z Sotto) | `retract_lift_below` | A | floats | mm |  | per extruder |

#### Retraction (Retrazione)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Retraction length (Lunghezza retrazione) | `retract_length` | S | floats | mm (zero to disable) |  | per extruder |
| Retraction Speed (Velocità di retrazione) | `retract_speed` | A | floats | mm/s |  | per extruder |
| Deretraction Speed (Velocità di deretrazione) | `deretract_speed` | A | floats | mm/s |  | per extruder |
| Deretraction extra length (Lunghezza deretrazione aggiuntiva) | `retract_restart_extra` | A | floats | mm |  | per extruder |
| Minimum travel after retraction (Spostamento minimo dopo una retrazione) | `retract_before_travel` | A | floats | mm |  | per extruder |
| Retract on layer change (Retrai al cambio layer) | `retract_layer_change` | A | bools |  |  | per extruder |
| Wipe while retracting (Pulisci durante la retrazione) | `wipe` | A | bools |  |  | per extruder |
| Retract amount before wipe (Retrai la quantità prima di pulire) | `retract_before_wipe` | A | percents | % |  | per extruder |

#### Retraction when tool is disabled (advanced settings for multi-extruder setups) (Retrazione quando lo strumento è disabilitato (impostazioni avanzate per setup multi-estrusore))

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Length (Lunghezza) | `retract_length_toolchange` | E | floats | mm (zero to disable) |  | per extruder |
| Extra length on restart (Lunghezza extra in ripresa) | `retract_restart_extra_toolchange` | E | floats | mm |  | per extruder |

### Single extruder MM setup (Setup Estrusore singolo MM)

#### Single extruder multimaterial parameters (Parametri  estrusore singolo materiale multiplo)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Cooling tube position (Posizione tubo di raffreddamento) | `cooling_tube_retraction` | A | float | mm | 0.. |  |
| Cooling tube length (Lunghezza del tubo di raffreddamento) | `cooling_tube_length` | A | float | mm | 0.. |  |
| Filament parking position (Posizione di parcheggio del filamento) | `parking_pos_retraction` | A | float | mm | 0.. |  |
| Extra loading distance (Distanza di caricamento aggiuntiva) | `extra_loading_move` | A | float | mm |  |  |
| Purging volume (Volume di spurgo) | `multimaterial_purging` | A | float | mm³ |  |  |
| High extruder current on filament swap (Alta corrente estrusore al cambio filamento) | `high_current_on_filament_swap` | E | bool |  |  |  |

### Notes (Note)

#### Notes (Note)

| Setting | Key | Mode | Type | Unit | Range / values | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Printer notes (Note stampante) | `printer_notes` | A | string |  |  |  |

## Preset keys with no field in the three tabs

Saved in the presets, but the GUI sets them elsewhere or not at all. CLI flags: see How to read.

| Preset | Key | Type | Mode in source |
| --- | --- | --- | --- |
| print | `inherits` | string | S |
| print | `print_settings_id` | string | S |
| filament | `filament_settings_id` | strings | S |
| filament | `filament_vendor` | string | S |
| filament | `inherits` | string | S |
| printer | `bed_custom_model` | string | A |
| printer | `bed_custom_texture` | string | A |
| printer | `default_filament_profile` | strings | S |
| printer | `default_print_profile` | string | S |
| printer | `inherits` | string | S |
| printer | `printer_model` | string | S |
| printer | `printer_settings_id` | string | S |
| printer | `printer_technology` | enum | S |
| printer | `printer_variant` | string | S |
| printer | `printer_vendor` | string | S |
| printer | `thumbnails_format` | enum | E |
| printer | `used_filament_compensation` | float | E |

## Command-line only options (not preset parameters)

Model transforms and actions of the CLI. The app does not expose them as parameters today. Flags that
exist only in GUI builds are left out: the PocketSlicer engine is built without the GUI.

| Family | Flag | Type | Meaning |
| --- | --- | --- | --- |
| Input | `--load` | Strings | Load configuration from the specified file. It can be used more than once to load options from multiple files. |
| Input | `--printer-profile` | String | Name of the printer preset used for slicing. |
| Input | `--print-profile` | String | Name of the print preset used for slicing. |
| Input | `--material-profile` | Strings | Name(s) of the material preset(s) used for slicing. Could be filaments or sla_material preset name(s) depending on printer tochnology |
| Actions | `--help` | Bool | Show this help. |
| Actions | `--help-fff` | Bool | Show the full list of print/G-code configuration options. |
| Actions | `--help-sla` | Bool | Show the full list of SLA print configuration options. |
| Actions | `--query-printer-models` | Bool | Get list of installed printer models into JSON. Note: To print printer models for required technology use 'printer-technology' option with value FFF or SLA. By default printer_technology is FFF. To print out JSON into file use 'output' option. To specify configuration folder use 'datadir' option. |
| Actions | `--query-print-filament-profiles` | Bool | Get list of print profiles and filament profiles for the selected 'printer-profile' into JSON. Note: To print out JSON into file use 'output' option. To specify configuration folder use 'datadir' option. |
| Actions | `--save` | String | Save configuration to the specified file. |
| Actions | `--info` | Bool | Write information about the model to the console. |
| Actions | `--export-obj` | Bool | Export the model(s) as OBJ. |
| Actions | `--export-stl` | Bool | Export the model(s) as STL. |
| Actions | `--export-3mf` | Bool | Export the model(s) as 3MF. |
| Actions | `--slice` | Bool | Slice the model as FFF or SLA based on the printer_technology configuration value and export the result. |
| Actions | `--export-sla` | Bool | Slice the model and export SLA printing layers as PNG. |
| Actions | `--export-gcode` | Bool | Slice the model and export toolpaths as G-code. |
| Transform | `--align-xy` | Point | Align the model to the given point. |
| Transform | `--cut` | Float | Cut model at the given Z. |
| Transform | `--center` | Point | Center the print around the given center. |
| Transform | `--dont-arrange` | Bool | Do not rearrange the given models before merging and keep their original XY coordinates. |
| Transform | `--ensure-on-bed` | Bool | Lift the object above the bed when it is partially below. Enabled by default, use --no-ensure-on-bed to disable. |
| Transform | `--duplicate` | Int | Multiply copies by this factor. |
| Transform | `--duplicate-grid` | Point | Multiply copies by creating a grid. |
| Transform | `--merge` | Bool | Arrange the supplied models in a plate and merge them in a single model in order to perform actions once. |
| Transform | `--rotate` | Float | Rotation angle around the Z axis in degrees. |
| Transform | `--rotate-x` | Float | Rotation angle around the X axis in degrees. |
| Transform | `--rotate-y` | Float | Rotation angle around the Y axis in degrees. |
| Transform | `--scale` | FloatOrPercent | Scaling factor or percentage. |
| Transform | `--split` | Bool | Detect unconnected parts in the given model(s) and split them into separate objects. |
| Transform | `--scale-to-fit` | Point3 | Scale to fit the given volume. |
| Misc | `--ignore-nonexistent-config` | Bool | Do not fail if a file supplied to --load does not exist. |
| Misc | `--config-compatibility` | Enum | This version of PrusaSlicer may not understand configurations produced by the newest PrusaSlicer versions. For example, newer PrusaSlicer may extend the list of supported firmware flavors. One may decide to bail out or to substitute an unknown value with a default silently or verbosely. |
| Misc | `--output` | String | The file where the output will be written (if not specified, it will be based on the input file). |
| Misc | `--datadir` | String | Load and store settings at the given directory. This is useful for maintaining different profiles or including configurations from a network storage. |
| Misc | `--threads` | Int | Sets the maximum number of threads the slicing process will use. If not defined, it will be decided automatically. |
| Misc | `--loglevel` | Int | Sets logging sensitivity. 0:fatal, 1:error, 2:warning, 3:info, 4:debug, 5:trace For example. loglevel=2 logs fatal, error and warning level messages. |

## Not in the web UI

**The settings in this section must not appear in the web UI.** Blocked settings never reach a job
(`binary_gcode` is set by the app); machine limits come from the `.ini` profile.
They are listed nowhere else in this document or in the CSV.

### Blocked settings

The backend refuses them as overrides (D23, D25, D30).

| Key | Setting | Where in the desktop GUI | Why |
| --- | --- | --- | --- |
| `binary_gcode` | Supports binary G-code | Printer Settings > General > Firmware | the app always sets 0: plain-text G-code (D25) |
| `host_type` | Host Type | no field in the three tabs | print host settings, can hold credentials (D23) |
| `octoprint_apikey` | octoprint_apikey | no field in the three tabs | old name of a print host key (D30) |
| `octoprint_cafile` | octoprint_cafile | no field in the three tabs | old name of a print host key (D30) |
| `octoprint_host` | octoprint_host | no field in the three tabs | old name of a print host key (D30) |
| `post_process` | Post-processing scripts | Print Settings > Output options > Post-processing scripts | runs programs in the container (D23) |
| `print_host` | Hostname, IP or URL | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_apikey` | API Key / Password | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_authorization_type` | Authorization Type | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_cafile` | HTTPS CA File | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_password` | Password | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_port` | Printer | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_ssl_ignore_revoke` | Ignore HTTPS certificate revocation checks | no field in the three tabs | print host settings, can hold credentials (D23) |
| `printhost_user` | User | no field in the three tabs | print host settings, can hold credentials (D23) |

### Machine limits

The whole *Printer Settings > Machine limits* page. Kept out of the web UI by the owner's choice
(2026-12-01). The API still accepts overrides of these keys (D31).

| Group | Setting | Key | Mode | Type | Unit |
| --- | --- | --- | --- | --- | --- |
| General | How to apply limits (Come applicare i limiti) | `machine_limits_usage` | A | enum |  |
| Maximum feedrates | Maximum feedrate X (Avanzamento massimo X) | `machine_max_feedrate_x` | A | floats | mm/s |
| Maximum feedrates | Maximum feedrate Y (Avanzamento massimo Y) | `machine_max_feedrate_y` | A | floats | mm/s |
| Maximum feedrates | Maximum feedrate Z (Avanzamento massimo Z) | `machine_max_feedrate_z` | A | floats | mm/s |
| Maximum feedrates | Maximum feedrate E (Avanzamento massimo E) | `machine_max_feedrate_e` | A | floats | mm/s |
| Maximum accelerations | Maximum acceleration X (Accelerazione massima X) | `machine_max_acceleration_x` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration Y (Accelerazione massima Y) | `machine_max_acceleration_y` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration Z (Accelerazione massima Z) | `machine_max_acceleration_z` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration E (Accelerazione massima E) | `machine_max_acceleration_e` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration when extruding (Accelerazione massima durante l'estrusione) | `machine_max_acceleration_extruding` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration when retracting (Accelerazione massima durante la retrazione) | `machine_max_acceleration_retracting` | A | floats | mm/s² |
| Maximum accelerations | Maximum acceleration for travel moves (Accelerazione massima per gli spostamenti) | `machine_max_acceleration_travel` | A | floats | mm/s² |
| Jerk limits | Maximum jerk X (Jerk massimo X) | `machine_max_jerk_x` | A | floats | mm/s |
| Jerk limits | Maximum jerk Y (Jerk massimo Y) | `machine_max_jerk_y` | A | floats | mm/s |
| Jerk limits | Maximum jerk Z (Jerk massimo Z) | `machine_max_jerk_z` | A | floats | mm/s |
| Jerk limits | Maximum jerk E (Jerk massimo E) | `machine_max_jerk_e` | A | floats | mm/s |
| Jerk limits | Maximum junction deviation (Junction deviation massima) | `machine_max_junction_deviation` | A | floats | mm |
| Minimum feedrates | Minimum feedrate when extruding (Avanzamento minimo durante estrusione) | `machine_min_extruding_rate` | A | floats | mm/s |
| Minimum feedrates | Minimum travel feedrate (Avanzamento minimo di spostamento) | `machine_min_travel_rate` | A | floats | mm/s |
