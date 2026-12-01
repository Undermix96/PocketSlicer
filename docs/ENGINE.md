# Engine: build and measured CLI behaviour

This document holds the **measured** facts about the engine image: how it is built, what the build
costs, and how the PrusaSlicer 2.9.7 console CLI actually behaves. It overrides the `[da verificare]`
claims in [`TECH_NOTES.md`](TECH_NOTES.md).

Other documents:
- Build recipe and commands: [`../engine/README.md`](../engine/README.md).
- Smoke test: [`../engine/test/README.md`](../engine/test/README.md).
- Facts read in the sources: [`research/2026-11-29-p1-engine.md`](research/2026-11-29-p1-engine.md).
- Decisions: D3, D5, D6, D8, D12, D15 in [`../DECISIONS.md`](../DECISIONS.md).

Each value below says whether it was **measured** (and by whom, when) or is an **estimate**.

## 1. Build

| Item | Value |
| --- | --- |
| PrusaSlicer | tag `version_2.9.7`, commit `450d70dd81c9b8990bc6bc8e690e31f82ddceb11` |
| Recipe | `engine/Dockerfile` at commit `9935cbc` |
| Base image | `debian:13-slim@sha256:8aa5a7bf…b44a0` (GCC 14.2.0, CMake 3.31.6) |
| CMake flags | `-DSLIC3R_GUI=no -DSLIC3R_STATIC=ON -DCMAKE_BUILD_TYPE=Release -DSLIC3R_PCH=OFF -DSLIC3R_BUILD_TESTS=OFF -DSLIC3R_ENABLE_FORMAT_STEP=OFF` |
| Deps excluded | wxWidgets, OpenCSG, Catch2, OCCT (D15) |
| Deps build-script patches | GMP, MPFR, OpenSSL parallelism capped to `JOBS`; oneTBB `TBB_STRICT=OFF` |
| Other requirements found | `python3` (z3), `zlib1g-dev`, `libpng-dev`, `LANG=C.UTF-8` (Boost archive) |

### First build on the Debian server (owner, 2026-11-29 evening, `JOBS=3`)

| Measure | Value | Kind |
| --- | --- | --- |
| Result | `runtime` and `source` targets built (owner report) | reported |
| Build duration | about 40 min (target not stated; the image creation time, 2026-11-29T22:29:50+01:00, is consistent with it) | owner's recollection; the exact `real` value was not read |
| RAM used by the build | about 3316 MiB, i.e. about 3.5 GB (host peak 24216 MiB at 22:23:42 minus baseline 20900 MiB, `free -m`) | estimate: other VMs and containers share the host, and 30 s sampling can miss the true peak |
| Build cache after the build (`docker system df`, whole server) | 27.28 GB | measured |
| Image `pocketslicer-engine:2.9.7-test` | 450 MB on disk, 127 MB content, ID `36c856f52581` | measured |
| `docker save \| gzip` archive | 125,760,674 bytes, SHA-256 `0d339f78…c60d9` (identical on the Debian server and the test VM) | measured |
| Sources tarball | 452,540,009 bytes (about 452 MB); `sha256sum -c SHA256SUMS` OK | measured |
| Binary `/opt/prusaslicer/bin/prusa-slicer` | 69,075,784 bytes | measured (smoke test) |

`JOBS=3` left headroom: D6 estimates about 10 GB of free RAM on the host before a build, so about
6.5 GB would remain at the peak (estimate). A higher value could shorten the build; not tried.

### Release builds on GitHub Actions (run 46455234338, 2026-11-30, `JOBS=4`, commit `3be5049`)

| Measure | amd64 (`ubuntu-24.04`) | arm64 (`ubuntu-24.04-arm`) |
| --- | --- | --- |
| Engine build (`runtime` target) | 2506 s | 2061 s |
| Runner root disk | 145 GB, 110 GB free after cleanup | 145 GB, 115 GB free after cleanup |
| Disk used by the build | about 5 GB | about 4 GB |

Measured from the job logs. The whole release run (plan, engines, app tests on both
architectures, publish) took about 49 minutes. Sources tarball of that build: 452,546,179
bytes. GMP, MPFR and GLEW are fetched from mirrors (R12).

The sources tarball is far below GitHub's release asset limit: each file must be under 2 GiB, with
no limit on the release total (checked 2026-11-30,
[`research/2026-11-30-release-limits.md`](research/2026-11-30-release-limits.md)).

### Runtime libraries (`ldd`, measured 2026-11-30)

Everything else is static. Per the recipe (`engine/Dockerfile`), the runtime stage installs only the
Debian packages that own these files:

`libstdc++.so.6`, `libpng16.so.16`, `libm.so.6`, `libgcc_s.so.1`, `libc.so.6`, `libz.so.1`,
`ld-linux-x86-64.so.2`. No OpenGL, D-Bus, curl or OpenSSL as shared libraries (curl and OpenSSL
are linked statically).

## 2. Smoke test (test VM, 2026-11-30)

Image `pocketslicer-engine:2.9.7-test` loaded with `docker load` on the Windows test VM (Docker
Desktop 4.98.0, Docker Engine 29.9.2), smoke image built from `engine/test`, run with
`--read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --network none`.

**Result: 10 passed, 0 failed, exit code 0.** Hardening observed inside the container: uid 10001,
root mounted `ro`, `CapBnd 0000000000000000`, `NoNewPrivs 1`, only `lo`.

| # | Check | Result |
| --- | --- | --- |
| 1 | `--help` exits 0, version | PASS. Header: `PrusaSlicer-2.9.7+UNKNOWN based on Slic3r (without GUI support)` |
| 2 | Shared libraries resolve | PASS (list above) |
| 3 | One STL sliced | PASS, 0.1 s |
| 4 | Two STLs on one plate | PASS with `--merge --no-dont-arrange` (see 3.1) |
| 5 | 3MF export, then slice the 3MF | PASS |
| 6 | Two `--load` files | PASS: `; layer_height = 0.3` from the second file |
| 7 | CLI option overrides the profile | PASS: `; layer_height = 0.15` |
| 8 | Statistics comments | PASS (exact lines in 3.3) |
| 9 | Malformed STL | PASS: exit 1, no G-code |
| 10 | Hardened run | PASS |

Timings are for tiny invented fixtures (a 20 mm cube, a 15 mm pyramid) and say nothing about real
models.

## 3. CLI behaviour (measured 2026-11-30 unless stated)

### 3.1 Several input files

| Command | Result |
| --- | --- |
| `--export-gcode … a.stl b.stl` (no option) | Exit 0, but **only the last file is in the G-code** (one object, the pyramid). From the source: each file is sliced as its own model to the same `--output` |
| `--merge` | **Segmentation fault, exit 139** |
| `--merge --no-dont-arrange` | Works: one G-code, both objects, arranged on the bed (`CENTER=120.500,110.000` and `CENTER=97.000,110.000` on a 220 × 220 bed) |

Probable cause, read in the source (research log), consistent with the crash but not confirmed:
`--merge` reads the `dont_arrange` option even when it was not given (possible null dereference);
`--no-dont-arrange` sets it, and the slice action then arranges the objects. This contradicts
TECH_NOTES §2, which says (translated) that by default the CLI arranges several models on the bed,
and that `--merge` arranges and merges them.

**For the app (P2):** slice several files on one plate with `--merge --no-dont-arrange`. Never pass
`--merge` alone.

### 3.2 Profiles

- `--load` accepts a **partial** `.ini` (measured: it slices). That keys not listed keep the
  built-in defaults is inferred, not checked key by key.
- Several `--load` files: the later one overrides the earlier one.
- A CLI option (`--layer-height 0.15`) overrides every loaded file.

### 3.3 Statistics comments (plain-text G-code, `gcode_flavor = klipper`)

```
; filament used [mm] = 1487.15
; filament used [cm3] = 3.58
; filament used [g] = 4.44
; total filament used [g] = 4.44
; total filament used for wipe tower [g] = 0.00
; estimated printing time (normal mode) = 19m 49s
; estimated first layer printing time (normal mode) = 46s
```

Interpretation, not tested: `[g]` appears because the profile sets `filament_density`. The config
block at the end of the file holds `; key = value` lines (measured only for `; layer_height`).

With `gcode_label_objects = firmware`, each object gets a Klipper
`EXCLUDE_OBJECT_DEFINE NAME='<file>_stl' CENTER=x,y POLYGON=[…]` line.

### 3.4 Errors and exit codes

| Case | Exit code | Output |
| --- | --- | --- |
| Malformed ASCII STL | 1 | `[error] Something is syntactically very wrong with this ASCII STL!` then `<path>: Loading of a model file failed.` |
| `--merge` alone | 139 (SIGSEGV) | nothing |
| Some upstream errors (from the source, not measured) | 0 | `process_actions` returns `bool` but uses `return 1` for some errors, so the CLI can exit 0 without writing G-code |

**For the app:** never trust the exit code alone. A job is successful only if the exit code is 0
**and** the output G-code exists, is non-empty and contains moves. Treat exit codes above 128 as a
crash.

### 3.5 Runtime environment

- Runs as uid 10001 with a read-only root filesystem, no capabilities and no network, when
  `--datadir` points to a writable path (the smoke test uses `/tmp/prusaslicer-datadir` on a tmpfs).
- Log lines carry a timestamp and a level (`[error]`). The smoke test merges stderr into stdout, so
  which stream they use is not yet known (to check in P2 for the adapter).

### 3.6 Presets from a config bundle and parameter overrides (measured 2026-11-30, P4 spike)

Setup: an **invented** config bundle built from the invented printer profile. The engine wrote the
full config with `--save` (344 keys); the keys were split into `[printer:…]` (80), `[filament:…]`
(63) and `[print:…]` (194) sections with the preset option lists of `Preset.cpp` (`version_2.9.7`).
Seven keys belong to no preset type (`colorprint_heights`, `duplicate_distance`, `extrusion_axis`,
`wipe_into_infill`, `wipe_into_objects`, `wiping_volumes_matrix`,
`wiping_volumes_use_custom_matrix`). This bundle is thinner than a real export: `--save` writes no
preset-only keys (`inherits`, `compatible_*`, print host keys), which are tested in a separate row.
The three sections were merged printer → filament → print →
overrides into one `.ini` and passed with a single `--load`; model: the 20 mm cube.

| Case | Exit | G-code | Note |
| --- | --- | --- | --- |
| Merged presets, no overrides | 0 | yes | |
| Plus preset-only keys (`inherits`, `compatible_printers_condition`, `compatible_prints_condition`, `host_type`, `print_host`, `printhost_apikey`, `printhost_cafile`), kept or removed | 0 | yes | The CLI accepts them in a loaded `.ini` |
| Overrides `layer_height 0.15`, `fill_density 35%`, `fill_pattern gyroid`, `perimeters 4`, `support_material 1`, `brim_width 5`, `temperature 222`, `bed_temperature 66` | 0 | yes | **All eight** appear unchanged in the G-code config block |
| `layer_height = abc` | 1 | no | `Invalid value provided for parameter layer_height: abc` |
| `fill_density = 150%` | 1 | no | `Value out of range: fill_density` |
| `perimeters = -1` | 1 | no | `Invalid value for --perimeters` |
| `layer_height = 0` | 1 | no | `Invalid value for --layer-height` |
| `layer_height = 5` (nozzle 0.4) | 0 | **no** | `Layer height can't be greater than nozzle diameter` (R11 case) |
| `fill_pattern = nope` | 0 | yes | **Replaced by the default `stars`**; only a log notice (`The following configuration values were substituted when loading …`) |
| `temperature = abc` | 0 | yes | **Silently becomes `0`**, no notice: the G-code turns the nozzle heater off (`M104 S0`) |
| `support_material = maybe` | 0 | yes | **Replaced by the default `0`**; only the substitution notice in the log |
| Unknown key `foo_unknown_key = 1` | 0 | yes | Silently ignored |

**For the app (P4):** the engine is not a validator. Some invalid values are replaced without an error (exit 0),
so the backend checks type, enum values and limits of every override before slicing (D24), and only
accepts keys present in the selected presets (D23). Engine errors that remain (cross-parameter
checks such as layer height vs nozzle) keep the existing handling (R11).

`fill_pattern` accepts 18 values: the option's own `set_enum` list, the same as `--help-fff`. The
`InfillPattern` enum type has 20 (`monotonic`, `monotoniclines` are used by other options);
`fill_pattern = monotonic` fails with exit 1 (`Invalid value for --fill-pattern`). Each option's own
enum list is the one to validate against.

#### Owner's real bundle (measured 2026-11-30 by Claude, outcomes and counts only)

The owner's bundle, exported with PrusaSlicer desktop, lives in the gitignored `private/` folder. No
value or preset name is recorded here.

- Sections: 1 printer (91 keys), 8 filaments (87 keys each), 3 prints (198 keys each), a `[presets]`
  section and no `[physical_printer:…]` section. Every line was `key = value`.
- Keys not in the `Preset.cpp` lists, as expected: the nozzle options and `printer_settings_id` in the
  printer preset, and `filament_settings_id` and `print_settings_id`. No list-valued `nozzle_diameter`
  or `temperature` (single extruder).
- `host_type` has a value in the printer preset; it is dropped anyway (D23). The other print host
  keys are empty.
- All **24 combinations** (1 × 8 × 3), merged and passed with a single `--load`, sliced the 20 mm
  cube with exit 0, a G-code with moves, no substitution notice and no error line.
- Fidelity: in every combination, 365 of the 367 merged keys appear in the G-code config block with
  the **identical** value. The other two, `compatible_printers` and `compatible_prints`, are preset
  metadata and are not written to the G-code.
- The eight P4 overrides applied to the active presets all appear unchanged in the G-code.

#### Whitespace and empty lists in values (measured 2026-11-30, independent review and Claude)

- Leading Unicode spaces in a list item are not trimmed by the engine: `temperature = <NBSP>215`
  becomes `0` with exit 0; `200,<NBSP>210` becomes `200,0`. ASCII space and TAB around items are
  trimmed (`200,<TAB>210` is read correctly).
- An empty list value (`temperature = `) slices with exit 0, but the nozzle temperature after the
  first layer falls back to the built-in default (`M104 S200` instead of the preset's 210). The same
  empty form is written by PrusaSlicer for some keys (`filament_cost = `), so empty values in
  **presets** are passed through unchanged, while an empty **override** is refused (D24).

#### Refusals with exit 0 (measured 2026-12-01, owner's bundle and invented bundle)

- Owner's printer (0.4 mm nozzle): layer height 0.30 and 0.35 mm slice; **0.40 mm** gives exit 0, no
  G-code and the last line `top_infill_extrusion_width=0.4 mm is too low to be printable at a layer
  height 0.4 mm`; **0.50 mm** gives `Layer height can't be greater than nozzle diameter`. The preset's
  `max_layer_height` (0.32) is not enforced: it only bounds variable layer height.
- A bed smaller than the model: exit 0, no G-code, `All objects are outside of the print volume.`
- Exit 1 while loading the job config: `Error while reading config file "<path>": ... Invalid value
  provided for parameter <key>: <value>` or `Error: The composite configation is not valid: ...`.
- The engine's last non-progress line is the reason in every case; a model load error is prefixed
  by a Boost log stamp (`[time] [thread] [error]`). The app reports all of these as
  `slice_rejected` with that line, sanitized (D26).

### 3.7 Plate export and slicing from a 3MF (measured 2026-12-01, P5 spike)

Invented inputs: `engine/test/fixtures/` (cube, pyramid, `printer-invented.ini`, 220 × 220 bed) and a
generated torus of 480,000 triangles (binary STL, 24 MB, not committed). Test VM, 4 CPUs.

- **The CLI cannot export its own arrangement.** `--merge --no-dont-arrange --export-3mf` (also with
  `--export-gcode` in the same run, either order) writes a 3MF whose `<item>` transforms are the
  identity: the parts overlap at their file coordinates. The arrangement happens only inside the
  slice action, on an internal copy (`EXCLUDE_OBJECT_DEFINE` in the G-code shows the arranged
  centres, the 3MF does not).
- **`--merge --dont-arrange --export-3mf`** collects STL and 3MF inputs into one 3MF: one `<object>`
  per part, one `<item>` per placed instance; transforms already in an input 3MF (rotation and
  translation) are kept, STL parts get the identity with their file coordinates (the torus keeps
  x = 5–115). One file alone works the same. `--merge` did not crash here (the crash in §3.1 is in
  the slice action).
- **Slicing a 3MF keeps its positions exactly.** Item transforms changed by hand (cube translated to
  30,40; pyramid rotated 90° and translated) gave `EXCLUDE_OBJECT_DEFINE` centres and polygons equal
  to the expected footprints to 0.001 mm, with `--dont-arrange` and also without it (a single 3MF
  input is not re-arranged).
- **Load time dominates for large meshes.** Torus STL: `--info` 43 s, `--export-3mf` 42 s,
  `--export-gcode` 46 s. Slicing the exported 3MF with `--dont-arrange`: **7 s**. The 3MF is 4.5 MB
  (zip) holding a 39 MB XML (240,008 vertices); Python `iterparse` reads its vertices in 1.2 s.
- **G-code comments** (plain text, `gcode_flavor = klipper`, `arc_fitting = disabled`): per layer
  `;LAYER_CHANGE`, `;Z:`, `;HEIGHT:`; per feature `;TYPE:<name>` and `;WIDTH:`. Types seen:
  `Custom`, `Skirt/Brim`, `Perimeter`, `External perimeter`, `Overhang perimeter`, `Internal infill`,
  `Solid infill`, `Support material`, `Support material interface`. `G90`, `M82` (absolute E in
  the invented printer) and `G92 E0` appear; no `G2`/`G3` with arc fitting disabled.
- **Preview size (prototype parser, not repo code).** Torus 3MF at 0.1 mm layers, 30 % infill,
  supports: G-code 12.6 MB, 473,888 lines, 299 layers, sliced in 12 s. Extrusion paths: 7,907 paths,
  427,096 vertices; Python 3.13 parse **1.2 s**; quantized (uint16 at 0.01 mm) **1.73 MB**, gzip
  1.52 MB. Larger G-codes scale about linearly (estimate, not measured).
- **The exported 3MF carries no print settings** (measured 2026-12-01): its parts are
  `3D/3dmodel.model`, `Metadata/Slic3r_PE_model.config` (object names, volumes) and
  `Metadata/Prusa_Slicer_wipe_tower_information.xml`; no `Slic3r_PE.config`. Sliced with `--load`,
  the G-code config block holds the loaded values (`layer_height = 0.15`, `fill_density = 35%`).
- **Overlapping parts are not refused**: a 3MF whose parts overlap logs
  `[error] gcode path conflicts found between <object> and <object>` (object names from the 3MF)
  and still exports G-code. The app's arrangement keeps parts apart (D27).
- **App path (P5, D27), checked by the real-engine tests in the app image:** prepare with
  `--merge --dont-arrange --export-3mf`, arrange in the app, slice the plate with
  `--dont-arrange`. The `EXCLUDE_OBJECT_DEFINE` centres equal the arranged footprints' centres
  to 0.01 mm (cube + pyramid, 220 × 220 bed).

### 3.8 Legacy value handling (read and measured 2026-12-01)

- `handle_legacy` in `PrintConfig.cpp` (2.9.7) rewrites some values on load: `octoprint_*` keys become
  the print host keys; `fill_density` without `%` is multiplied by 100; `perimeter_acceleration = 25`
  and `infill_acceleration = 50` become 0; `skirt_height = -1` becomes `draft_shield = enabled`;
  old enum values (`pillars`, `draft_shield` and `gcode_label_objects` as 0/1, …) are mapped. The app
  refuses these as overrides (D30).
- `first_layer_height = 50%` and `150%` (invented printer, 0.4 mm nozzle, layer 0.2 mm): exit 0, no
  G-code, `First layer height can't be greater than nozzle diameter`. The value is not read as a
  percentage of the layer height; the engine refuses it, and the app shows that reason (D26).
  `first_layer_height = 0.1` slices with `;Z:0.1` as expected.
- The schema generator strips `//` and `/* */` comments before parsing (2026-12-01): commented-out
  options (`infill_only_where_needed`, `pad_edge_radius`) and limits (`min = 0` of the two support
  contact distances) are no longer in `option_schema.json`.

### 3.9 Viewer data on a large plate (measured 2026-12-01, e2e stack on the test VM)

Invented torus (480,000 triangles) uploaded as a 4.5 MB 3MF, layer height 0.1 mm, 30 % infill,
supports, invented 220 × 220 printer: prepare (conversion + arrangement) 7 s, slice 11 s, G-code
13.1 MB. First `GET /preview` (parse and cache) 2.2 s, 1.9 MB; plate mesh 8.6 MB. In the desktop
app's browser (with a GPU; indicative, not a phone): preview download 139 ms, decode 11 ms, building
the layer view 165 ms (299 layers, 441,428 vertices), each layer change 2–3 ms; plate view 83 ms.
The phone check is the owner's (R15).
