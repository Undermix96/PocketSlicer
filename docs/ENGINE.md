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
