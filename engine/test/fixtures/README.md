# Smoke test fixtures

All files here are **invented** for the engine smoke test ([`../smoke-test.sh`](../smoke-test.sh)).
They describe no real printer, filament or part. The owner's real profiles never go here: they
belong in the gitignored `private/` folder.

| File | Content |
| --- | --- |
| `cube-20mm-invented.stl` | ASCII STL, 20 mm cube, 12 facets |
| `pyramid-15mm-invented.stl` | ASCII STL, square pyramid, 15 mm base, 15 mm high, 6 facets |
| `malformed-invented.stl` | Broken ASCII STL, larger than 212 bytes so it reaches the ASCII parser: one valid facet, then a non-numeric coordinate, missing coordinates and no `endsolid`. Must make the CLI fail |
| `printer-invented.ini` | Partial config: 220 × 220 mm bed, 0.4 mm nozzle, Klipper flavor, object labels for Klipper's exclude-object, layer height 0.2 mm |
| `override-invented.ini` | `layer_height = 0.3`, loaded after `printer-invented.ini` |
| `bundle-invented.ini` | Config bundle (D22) with one print, one filament and one printer preset holding every key of their type, built from `printer-invented.ini` (the engine wrote the full config with `--save`; keys split with the `Preset.cpp` option lists of `version_2.9.7`, 2026-11-30). Adds invented preset-only keys, denied keys with invented values (`post_process`, print host keys, D23), an SLA section and a physical printer section, which the app must ignore. Used by the app tests (`tests/`) |

Format: the STL files were written once with a throwaway script in the session of 2026-11-29; edit
them by hand if needed. The `.ini` keys were checked against `src/libslic3r/PrintConfig.cpp` on tag
`version_2.9.7` (2026-11-29).
