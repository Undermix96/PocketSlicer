# Decisions

Durable architectural and technical decisions for PocketSlicer, numbered `D<n>`, newest at the bottom.
Entries are never renumbered or rewritten; superseded ones are marked. A `TBD` placeholder may be filled in once, noting the date. Cite them in code as `D<n>`.
Work state lives in Heph, not here. Facts and sources behind these decisions:
[`docs/research/`](docs/research/). Risks: [`docs/RISKS.md`](docs/RISKS.md).

---

## D1 — Project bootstrap (2026-11-29)

Decision: Start PocketSlicer as a Python project; repository public; work state tracked in Heph, decisions in this file.

Why: The handoff suggests a Python + FastAPI backend around a CLI subprocess; the repo is public because the code is published under AGPL-3.0 (D4) and images are built by public CI (D7). Created with the Heph new-project skill.

Alternatives rejected:

- Node.js / TypeScript backend: the handoff suggests Python + FastAPI, a thin wrapper around a CLI subprocess. (Filled in 2026-11-29; was `TBD`.)

## D2 — Approach: PrusaSlicer CLI in a container, driven by a mobile web app (2026-11-29)

Decision: Run the PrusaSlicer **console (CLI)** build in a Docker container. A web app uploads models, picks profiles, runs the CLI as a background job and sends the G-code to Klipper through the Moonraker API. Backend and frontend talk only over a REST API, and the frontend is a folder of static files that can be replaced. Interactive GUI tools (support/seam painting, modifiers, advanced cut, variable layer height) are out of scope. Manual object placement is postponed; early prototypes use the CLI auto-arrange *(superseded by D27, 2026-12-01: the app arranges the plate)*. Details: [`docs/HANDOFF.md`](docs/HANDOFF.md), sections "Soluzione scelta" and "Decisioni prese".

Why: The user wants to slice from a phone, self-hosted, without streaming a remote desktop.

Alternatives rejected:

- Remote desktop containers (Selkies, noVNC, Kasm): the user does not want desktop streaming, and they are awkward on a phone.
- Prusa EasyPrint: cloud only, predefined printers only, no custom `.ini`.
- SimplyPrint cloud slicer: not self-hosted.
- Trident Studio (OrcaSlicer headless): not PrusaSlicer. Kept as a possible fallback.
- Fork of PrusaSlicer with a native web UI: would mean rewriting hundreds of thousands of lines of UI.
- WASM port of PrusaSlicer 3.0: months of work, and the result is still the desktop ImGui UI, not mobile-friendly.

## D3 — Engine: PrusaSlicer `version_2.9.7`, console, static, pinned (2026-11-29)

Decision: Build PrusaSlicer from source at tag `version_2.9.7` with `-DSLIC3R_GUI=no -DSLIC3R_STATIC=ON -DCMAKE_BUILD_TYPE=Release`, using Prusa's `deps/` script, in a multi-stage Dockerfile. The version is pinned; the user decides upgrades by hand.

Why: The static build with Prusa's deps is the only Linux build Prusa supports. The 3.0 master cannot be built without the GUI yet ("Non-GUI build is not supported yet") and changes `--load` to JSON only ([`docs/TECH_NOTES.md`](docs/TECH_NOTES.md) §4).

Alternatives rejected:

- Debian `prusa-slicer` package: lags behind releases and uses distro libs, which Prusa does not support.
- Flathub or AppImage: GUI-oriented, and Prusa no longer ships an AppImage (unverified, TECH_NOTES §1).
- 3.0 alpha: not buildable as console, and the profile format and CLI are changing.

## D4 — License: AGPL-3.0 (2026-11-29)

Decision: All PocketSlicer code (backend, frontend, Dockerfiles, scripts) is licensed **AGPL-3.0-or-later** (SPDX `AGPL-3.0-or-later`; qualifier filled in 2026-11-29, was `TBD`). This matches PrusaSlicer's source headers ("AGPLv3 or higher"). This deviates from the owner's default of MIT for public repos.

Why: PrusaSlicer is AGPL-3.0 (verified on tag `version_2.9.7`, 2026-11-29). With the same license we may reuse or adapt PrusaSlicer code and could link `libslic3r` later, and nobody can turn the project into a closed hosted service. Obligations for the PrusaSlicer binary are the same under either license. Analysis: [`docs/research/2026-11-29-session-research.md`](docs/research/2026-11-29-session-research.md) §5. This is our interpretation, not legal advice.

Alternatives rejected:

- MIT: possible as long as PrusaSlicer stays a separate process, but it forbids copying PrusaSlicer code and allows closed SaaS forks.

## D5 — Two images: `engine` and `app`; local test builds reuse the engine (2026-11-29)

Decision: `engine` holds only the PrusaSlicer binary, `resources/` and the AGPL text. It is slow to build and is rebuilt only when the PrusaSlicer version or build flags change. `app` (backend + frontend) starts `FROM ${ENGINE_IMAGE}` and is fast to build. On the test VM, Claude builds `app` test images locally on top of an engine image loaded with `docker load`, with no PrusaSlicer compilation there.

Why: Compilation takes 30 min to 2+ h (estimate, to measure in P1) and the test VM is small (about 8 GB RAM). App changes should take seconds or minutes.

Alternatives rejected:

- Single Dockerfile with every stage: every app change would rebuild or need the whole toolchain cache.
- Transfer a binary tarball instead of an image: an image is simpler to consume with `FROM`/`COPY --from`.

## D6 — Engine test builds run on the Debian production server (2026-11-29)

Decision: Every engine build used for **tests** (2.9.7 now, 3.x in future) is built by the owner on the Debian 13 x86 production server with Docker, with `JOBS=3` as a starting value, then transferred to the test VM with `docker save` | gzip → copy → `docker load`. This deviates from the owner's rule "the server never builds". The deviation covers engine test builds only. The production server still only pulls published images to run them.

Why: The test VM has too little RAM for a fast build. CI round trips are too slow for iterating during feasibility. The production server has the most spare capacity (about 10 GB RAM free, an estimate).

Alternatives rejected:

- Build on the test VM: about 8 GB RAM means a slow `-j2` build, and WSL2 limits memory.
- CI only: every attempt is a multi-hour round trip.

## D7 — Public images: GitHub Actions, manual trigger only (2026-11-29)

Decision: Public images are built only by GitHub Actions with `workflow_dispatch`. There are no builds on push. Each run publishes the image on GHCR and creates a GitHub Release, using the owner's CalVer scheme with a git tag and a list of commits since the previous release. *(Versioning scheme superseded by D13, 2026-11-29.)*

Why: Each public image should match a public commit, which also serves as AGPL Corresponding Source evidence. The owner does not want a build on every push. Standard runners are free and unlimited on public repos (verified 2026-11-29).

Alternatives rejected:

- Build on every push: wastes hours of CI and creates noise.
- Images pushed from the Debian server: not reproducible from public CI, and against the "server never builds" rule.

## D8 — Release contents for AGPL compliance: no compiled binaries (2026-11-29)

Decision: A GitHub Release contains:
- notes: commits since the previous release, the PrusaSlicer tag and commit, and the image digest(s);
- GitHub's automatic source archive of this repo;
- **one tarball with the sources** (not compiled) of PrusaSlicer and of the static deps, as downloaded by the build.

There are no binary tarballs. The compiled PrusaSlicer is distributed only inside the GHCR image. The image ships the AGPL text, and the UI will link to the source.

Why: Publishing the image counts as distributing object code (AGPL §6; our interpretation, see D4 and R5). §6(d) lets source sit on another server only if we *ensure* it stays available, which we cannot guarantee for upstream URLs. The owner wants to release as little as possible. Tarball size will be measured in P1.

Alternatives rejected:

- Binary tarball in releases: not needed. The owner does not want it.
- Binaries committed to git: GitHub rejects files over 100 MB, and they bloat history.
- Only links to upstream sources: does not ensure availability (§6(d)).

## D9 — Architectures: amd64 + arm64, native CI builds (2026-11-29)

Decision: Public images are multi-arch, amd64 + arm64. Each architecture is built natively on its own runner (`ubuntu-24.04`, `ubuntu-24.04-arm`) and they are merged into one manifest. Test builds are amd64 only, because both hosts are x86. arm64 is smoke-tested in CI.

Why: This is the owner's multi-arch rule. Native arm64 runners are free on public repos (verified 2026-11-29). The 14 GB runner disk is the main risk: free the disk first and measure in P3.

Alternatives rejected:

- arm64 under QEMU on an x64 runner: likely far beyond the 6 h job limit (estimate).
- amd64 only: no longer needed now that native arm64 runners are free.

## D10 — No authentication in early prototypes; LAN/VPN only (2026-11-29)

Decision: Prototypes P2–P5 have no authentication. The app must be reachable only on the LAN or behind a VPN (for example Tailscale or WireGuard). Revisit at the start of P6 (Prototype 4). Public images released before then (from P3) carry a LAN/VPN-only warning in the README and release notes. This deviates from the owner's rule "always verify auth in the app".

Why: The owner's choice, to keep the first prototypes minimal.

Alternatives rejected:

- Static token from an environment variable from P2: cheap, but the owner preferred to postpone it.

## D11 — Name: PocketSlicer; no "Prusa" in name or logo (2026-11-29)

Decision: The project is called **PocketSlicer**. "Prusa" never appears in the name, logo or branding. Mentions are descriptive only ("uses the PrusaSlicer engine"), and we state that we are not affiliated with Prusa Research.

Why: "Prusa" and "PrusaSlicer" are trademarks of Prusa Research. Their trademark policy was not checked (2026-11-29).

Alternatives rejected:

- Names containing "Prusa" (for example "PrusaSlicer Web"): trademark risk, and they would suggest endorsement.

## D12 — PrusaSlicer stays a separate process behind the CLI (2026-11-29)

Decision: The backend calls PrusaSlicer only as a subprocess through its CLI, behind one engine interface (one adapter per slicer engine). Do not break: do not link `libslic3r` or vendor PrusaSlicer code without a new decision entry. AGPL-3.0 (D4) allows it, but it changes the build, the release contents and the upgrade path.

Why: A clean boundary keeps upgrades (3.x, D3) to an adapter change and keeps the engine image independent (D5). It also avoids vendor lock-in.

Alternatives rejected:

- Python or C++ bindings to `libslic3r`: tight coupling to a moving internal API.

## D13 — Image and release versioning: `YYYY.MM.DD-b<n>` with a global build counter (2026-11-29)

Decision: Every published image and its GitHub Release are tagged `YYYY.MM.DD-b<n>` (corrected the same day by the owner: dots, not dashes, in the date). The date is the UTC build date. `<n>` is an absolute build counter that keeps growing and never resets on a new day (for example `2026.12.03-b1`, `2026.12.03-b2`, `2026.12.10-b3`). The git tag has the same name. How the counter is stored and incremented, for example derived from the last release tag rather than the workflow run number, is decided in P3. Whether `latest` is also pushed is decided in P3 as well; the owner's default rule includes it.
Why: This is the owner's choice. A global counter gives a single, strictly increasing build number across days. The date keeps tags readable.
Alternatives rejected:

- The owner's default CalVer `YYYY.MM.DD-b<N>` with a counter that resets each day: the owner prefers a counter that never resets.
- `YYYY-MM-DD-b<n>` (dashes): first proposal, replaced by the owner with dots.
- SemVer: no public API contract to version, and the engine version is already recorded in the release notes (D8).

## D14 — Repo hygiene from P1: gitleaks, lint workflow, Dependabot (2026-11-29)

Decision: From P1, the repo has:
- a pre-commit hook (`.pre-commit-config.yaml` → `scripts/gitleaks-staged.sh`): git runs on the host and pipes the staged diff to the gitleaks image on stdin. No Go toolchain is needed, and git worktrees are scanned correctly;
- `scripts/lint.sh`, the single definition of the lint checks: gitleaks over the whole history (it fails if gitleaks reports a git error or scans no commits), shellcheck on tracked `*.sh`, hadolint on tracked Dockerfiles (`.hadolint.yaml`). Tool images are pinned by digest in `scripts/tool-images.sh`;
- a `lint` GitHub Actions workflow on push to `main` and on pull requests that runs `scripts/lint.sh`. The checkout action is pinned by commit SHA and the token is read-only. It **never builds images**, so D7 (image builds on manual trigger only) still holds;
- Dependabot, weekly and grouped, for the `engine/` Docker base images and for GitHub Actions. PrusaSlicer is not managed by Dependabot (pinned by D3). Dependabot reads only literal `FROM image@digest` lines, so base images Dependabot should update are not taken from an `ARG`. The lint tool images are updated by hand.

Versions and digests checked on 2026-11-29: [`docs/research/2026-11-29-p1-engine.md`](docs/research/2026-11-29-p1-engine.md).

Why: The owner's rules require secret scanning in pre-commit and CI and weekly grouped Dependabot updates. The open question said to add them with the first code, which arrives in P1. Owner's choice on 2026-11-29. One script for CI and local runs keeps "run exactly the checks CI runs" true.

Alternatives rejected:

- gitleaks pre-commit only, CI later in P3: leaves pushes unchecked until P3.
- Postpone everything to P3: same gap, and P1 already adds shell scripts and Dockerfiles worth linting.
- A `docker_image` hook that mounts the repo, including the `gitleaks-docker` hook shipped by gitleaks (which also runs an unpinned image): in a git worktree `.git` points outside the mount, gitleaks logs a git error and still exits 0, so the hook fails open (found by the independent review, 2026-11-29).
- hadolint DL3008 (pin apt versions) enforced: Debian mirrors drop old versions, so pins break rebuilds; the base image is pinned by digest instead.

## D15 — Engine without STEP import (no OCCT) (2026-11-29)

Decision: The engine is built with `-DSLIC3R_ENABLE_FORMAT_STEP=OFF`, and OCCT is excluded from the deps bundle. Also excluded, because the console build does not use them: wxWidgets and OpenCSG (GUI only) and Catch2 (tests, with `-DSLIC3R_BUILD_TESTS=OFF`). The input formats are STL and 3MF, as in the handoff. STEP can come back only with a new decision.

Why: OCCT is one of the heaviest dependencies to compile, and nobody asked for STEP. Leaving it out shortens the engine build on the shared Debian server (D6, R2) and makes the image and the sources tarball (D8) smaller. Owner's choice on 2026-11-29.

Alternatives rejected:

- Full build like Prusa's releases, with STEP: longer build and more RAM for a format that is not needed.

## D16 — Configuration only through the environment at container creation (2026-11-30)

Decision: Everything that differs between installations is configured through environment variables when the container is created (typically an `.env` file read by Docker Compose): Moonraker URL, optional API key (`MOONRAKER_API_KEY` or `MOONRAKER_API_KEY_FILE` for Docker secrets), optional upload subfolder, retention, upload size limit, slicing timeout and threads, port and log level. The repo ships only `.env.example` with invented values. Retention defaults to 24 hours. A missing or invalid value never crashes the app: it logs a warning, shows the problem in the UI, falls back to a safe default, and disables only the feature that needs it (for example, sending to the printer without `MOONRAKER_URL`). Secrets are never returned by the API (`/api/config` reports only what is configured).

Why: The project is public and self-hosted, so per-installation data must not live in the code or the repo. Owner's choice on 2026-11-30, including the 24-hour retention default.

Alternatives rejected:

- A settings page in the UI: needs persistence and auth (no auth until P6, D10).
- A config file inside the image: users would have to rebuild or mount it; environment variables are the Docker norm.

## D17 — App runtime: Python 3.15 installed with uv (2026-11-30)

Decision: The app image installs CPython 3.15 with uv on top of the engine image (D5), and Python dependencies come from the uv lockfile (`uv.lock`). Development, CI and the image use the same version (`.python-version`).

Why: One Python version everywhere and a locked install. Debian 13 ships Python 3.13 only. Owner's choice on 2026-11-30.

Alternatives rejected:

- Debian's `python3` (3.13): smaller image, but a second Python version to keep in sync with development.

## D18 — UI languages: English and Italian from the first prototype (2026-11-30)

Decision: The UI is in English (default) and Italian, chosen from the browser language. User-visible text lives only in translation files (`frontend/i18n/*.json`); the API returns stable error codes, never display text.

Why: Public project (English) with an Italian owner, and the owner's rule of i18n keys from day one. Owner's choice on 2026-11-30.

Alternatives rejected:

- English only for now: the owner wants Italian from the start; the key structure is the same either way.

## D19 — Release tag counter and `latest` (2026-11-30)

Decision: Fills the points D13 left open. The release workflow computes `<n>` as the highest `b<n>` among the existing `YYYY.MM.DD-b<n>` git tags plus one (1 when there is none); the date is the UTC date of the run. Every release also moves the `latest` image tag. The version is passed to the app image as a build argument and shown in the UI.

Why: Owner's choice on 2026-11-30. The counter is rebuilt from the repository itself, so it survives deleted workflow runs and needs no stored state.

Alternatives rejected:

- The workflow run number: it resets if the workflow is renamed and counts failed runs.
- No `latest` tag: the owner's default rule includes it and it keeps the example compose file simple.

## D20 — Engine image published separately and reused by content hash (2026-11-30)

Decision: The release workflow publishes the engine image as `ghcr.io/undermix96/pocketslicer-engine:<hash>`, where `<hash>` is the SHA-256 (first 16 hex digits) of `engine/Dockerfile` and `engine/build-step.sh`. It builds the engine only when no image with that hash exists, and publishes with it the sources tarball as `<hash>-sources`, which every release re-attaches (D8). The app image is built `FROM` the engine image of the same architecture.

Why: The engine takes tens of minutes per architecture and changes rarely; app releases should take minutes. Owner's choice on 2026-11-30. Same split as D5, applied to CI.

Alternatives rejected:

- Rebuild the engine on every release: about an hour or more per release for no change.
- A CI build cache instead of a published image: limited cache size and eviction make reuse unreliable (R3).

## D21 — First public release without a prior legal review (2026-11-30)

Decision: Images and releases are public from the first release, as planned in D8 (source tarball, AGPL text, LAN/VPN warning), without waiting for the review of the AGPL/LGPL obligations that R5 recommends. The owner accepts this risk; the review stays recommended before wider promotion.

Why: Owner's decision on 2026-11-30, to test the published image on the real printer without a private registry.

Alternatives rejected:

- Keep the GHCR packages private until the review: needs a token on the server and delays the first public release.

## D22 — Presets come from a PrusaSlicer config bundle, merged into one job config (2026-11-30)

Decision: The `profiles/` folder holds PrusaSlicer **config bundles** (File → Export → Export Config Bundle). The app reads their `[printer:…]`, `[filament:…]` and `[print:…]` sections as separate presets and ignores SLA, `[physical_printer:…]` and `[presets]` sections. For each job the user picks one printer, one filament and one print preset; the app merges them in that order, then the overrides (later wins), writes the result as `config.ini` in the job folder and passes it as the only `--load`. Values from the bundle are copied as written by PrusaSlicer, except the keys D23 drops. A preset is identified by its bundle file, type and name. P2 single-file profiles ("Export Config", no sections) are no longer used: such a file produces a warning in the page that says how to export a bundle. This deviates from the HANDOFF suggestion of several `--load` files.

Why: Owner's choice on 2026-11-30: one export from the PrusaSlicer menu is the easiest path for other users, and it contains every user preset with all its keys (research log 2026-11-30-p4-profiles §1–2). One merged file per job keeps the engine port and the CLI arguments unchanged and records exactly what was sliced. Keeping both layouts would double the UI and the tests.

Alternatives rejected:

- Three folders of single preset files copied from PrusaSlicer's data folder: harder for other users to find.
- Several `--load` files per job: works (docs/ENGINE.md §3.2), but the merged file is needed anyway to apply and record the overrides.
- Keep P2 single-file profiles as a second mode: two paths through UI and tests for one owner's migration.

## D23 — Any preset parameter can be overridden; the backend refuses only unsafe keys (2026-11-30)

Decision: There is no whitelist of overridable parameters. An override is accepted when its key exists in the merged config of the selected presets, its key is not denied, and its value is valid for the parameter (D24). Which parameters the UI offers is the frontend's choice (P4: the HANDOFF list; later a simple and an advanced mode). Do not break: the keys `post_process`, `host_type`, `print_host` and every `printhost_*` key are dropped from presets on read, refused as overrides, never written to a job config, never returned by the API and never logged. The list lives in the domain code, not in runtime configuration, because it is a security boundary tied to the pinned engine (D3). This supersedes the configurable whitelist in the HANDOFF ("Prototipo 2").

Why: Owner's choice on 2026-11-30: users must be able to change every parameter. `post_process` runs programs inside the container; the print host keys can hold credentials (research log 2026-11-30-p4-profiles §2).

Alternatives rejected:

- A whitelist in a configuration file (HANDOFF): the owner wants every parameter editable.
- A denylist editable through the environment: a deployment could re-enable script execution by mistake.

## D24 — Override values are validated against a schema generated from the PrusaSlicer source (2026-11-30)

Decision: A script reads `src/libslic3r/PrintConfig.cpp` at the pinned tag (D3) and generates a committed JSON schema of every option: type (bool, int, float, percent, float-or-percent, enum, string, point, point3, their vector forms, and whether `nil` is allowed), the option's own closed enum values (open enums such as `fill_density` are suggestions, not checked), `min`/`max` with named constants resolved (for example `max_temp`), and category. The backend validates every override against it (type, enum value, limits, one line without control characters, length cap) and refuses invalid values with a stable error code. The file is never edited by hand; it is regenerated, and the diff reviewed, whenever the engine version changes. Labels, tooltips and units (`sidetext`) are PrusaSlicer display text and are not copied into the schema; UI text stays in the translation files (D18).

Why: Measured on 2.9.7 (docs/ENGINE.md §3.6): the engine accepts some invalid values with exit 0: `temperature = abc` becomes 0 with no notice (the nozzle heater is turned off), an unknown `fill_pattern` becomes the default `stars` with only a log notice. It cannot be the validator. Owner's choice on 2026-11-30. The same schema will feed the future "all parameters" UI.

Alternatives rejected:

- Infer the type from the preset value: no enum values or limits, so a wrong pattern still becomes `stars`.
- Validate only in the UI: any other client could start a print with the nozzle heater off.
- Parse `--help-fff`: free text without types or limits.
- Link `libslic3r` to read the definitions: forbidden without a new decision (D12).

## D25 — Job configs always produce plain-text G-code (2026-11-30)

Decision: Every job config sets `binary_gcode = 0` after the presets and the overrides, and `binary_gcode` cannot be overridden (`parameter_not_allowed`). Do not break: the list of fixed values lives next to the denied keys in `domain/presets.py`.

Why: Klipper reads only plain-text G-code, and the app reads the statistics and checks the moves in the text (R11). Recent PrusaSlicer presets can enable binary G-code (`.bgcode`), and an override could too (found by the independent review of the P4 backend, 2026-11-30).

Alternatives rejected:

- Leave it to the presets: a bundle exported from a printer profile with binary G-code would produce files the printer cannot read.
- Refuse presets that enable it: the owner would have to edit PrusaSlicer presets that work for other printers.

## D26 — Engine refusals are shown with PrusaSlicer's own reason (2026-12-01)

Decision: When PrusaSlicer refuses a job (exit 0 without G-code, or exit 1 while loading or validating the job config), the job fails with the code `slice_rejected` and carries the engine's last message as `error_detail`, untranslated and sanitized: paths become `<path>` (quoted paths up to the closing quote), model file names and their G-code label form (`cube.stl`, `cube_stl`) become `<model>` in one pass, at most 300 characters. Bare stems are not replaced, so a model named `Layer.stl` cannot turn "Layer height" into "<model> height"; on-disk model names use only `[A-Za-z0-9._-]`, so their paths hold no blanks. The reason may name a print setting and its value (for example `Invalid value provided for parameter layer_height: abc`): settings are not personal data. Do not break: for jobs with a 3MF model the reason is never written to the container log (`reason=withheld (3mf)`), because a 3MF names its objects freely inside the file and the engine quotes those names; the page still shows it to the user who uploaded the file. The page shows it under the translated error. Every failed slice also writes a `slice failed` warning to the container log with the error code, exit code and the same sanitized reason. This is a narrow exception to D18 (the API returns codes, not display text): the engine's text cannot be translated, and it names the exact setting.

Why: Found in the owner's P4 test on 2026-12-01: a layer height of 0.4 mm and more gave only "no G-code produced", while PrusaSlicer had said why (extrusion width too low for the layer height; layer height above the nozzle diameter). The owner asked for the reason in the page and for less generic container logs.

Alternatives rejected:

- A translated code per known message: PrusaSlicer has hundreds of validation messages; the list would always be incomplete.
- Show the raw engine log: it holds paths and model names, and it is long.

## D27 — The app arranges the plate; the engine slices that plate from a 3MF (2026-12-01)

Decision: Jobs work in two steps. On upload the engine converts the models once into one 3MF
(`--merge --dont-arrange --export-3mf`, the "model"). The backend arranges the parts on the bed with
its own algorithm (pure domain code): it only changes the translation of each `<item>` transform,
keeps rotations, never rotates parts, and centres a single part on the bed. Parts that cannot fit
the bed refuse the plate with a stable code before slicing. The arranged 3MF (the "plate") is what
the plate viewer shows and what the engine slices, with `--dont-arrange`. Changing presets or
overrides re-arranges without the engine and without re-uploading. Do not break: the engine never
re-arranges a plate (`--dont-arrange` on every slice), or the viewer would show a different plate
from the one printed. This supersedes the "auto-arrange by the CLI" of D2 and the `--merge
--no-dont-arrange` slice of P2; HANDOFF "Dopo" already planned 3MF transforms plus `--dont-arrange`
for manual placement, which will reuse this path.

Why: Measured on 2.9.7 (docs/ENGINE.md §3.7): the CLI arranges only inside the slice action and
cannot export its arrangement, but it slices a 3MF at its transforms exactly. The owner wants the
plate viewer to show the real positions before slicing (owner's choice on 2026-12-01, between this,
a plate only after slicing, and an indicative browser layout). Loading a large STL costs the engine
about 40 s while slicing the converted 3MF takes 7 s, so converting once also makes re-slicing faster.

Alternatives rejected:

- Plate shown only after slicing, with PrusaSlicer's arrangement read from the G-code: no preview of
  positions before slicing.
- Indicative layout in the browser, sliced with the CLI arrangement: positions could change.
- A full slice to learn the arrangement before showing it: costs a slice per settings change.

## D28 — Viewer data is served as compact binary built by the backend and cached in the job folder (2026-12-01)

Decision: The backend (pure domain code) builds two versioned little-endian binary formats: the
**plate mesh** (per part: indexed vertices with the plate transform applied) and the **G-code
preview** (per layer: Z, height; per extrusion path: feature type, width, vertex count, vertices as
uint16 at 0.01 mm from the bed origin; a type table naming PrusaSlicer's `;TYPE:` values). The
preview parser follows G0/G1/G2/G3 (arcs linearized), G90/G91, M82/M83, G92 and the PrusaSlicer
comments; only extruding moves are kept. The browser decodes them in a Web Worker. Both files are
derived data cached in the job folder with the job's retention and rebuilt when missing: an
exception to the owner's rule "never store derived data", because building them costs seconds
(docs/ENGINE.md §3.7). Travel moves are not in the format yet; the version and the open type table
let them be added later.

Why: Owner's choice on 2026-12-01: parse in the backend so the phone downloads a few MB and parses
no text; revisit after long use if needed. A 480k-triangle plate is a 39 MB XML that a phone
should not parse; the G-code preview is about 7 times smaller than the G-code.

Alternatives rejected:

- Raw G-code parsed in the browser: large download and parsing on the phone.
- three.js 3MFLoader for the plate: parses the 3MF XML in the browser (research log 2026-12-01 §1).
- JSON: several times larger than the binary.

## D29 — three.js vendored and loaded through an import map, no build step (2026-12-01) — superseded by D43

Decision: The frontend stays without a build step. three.js r187 (MIT) is vendored in
`frontend/vendor/three/`: `three.module.js`, `three.core.js`, `OrbitControls.js` and the license,
unchanged from the npm tarball (integrity checked). A README there gives the version, the date of
the check and the update steps; a test checks the SHA-256 of every vendored file. Modules import
`three` and `three/addons/…` through an import map in `index.html`, the same specifiers a bundler
uses. Updates are manual (Dependabot does not see vendored files, R16).

Why: Owner's choice on 2026-12-01, after weighing a later, richer UI (P6): the import map keeps the
viewer code bundler-ready, so adopting npm and a bundler in P6 means removing the import map and
`vendor/`, not rewriting the viewers. The P6 stack is chosen in P6, with its design.

Alternatives rejected:

- npm + a bundler now: brings Node and a build step into the image before the P6 stack is designed.
- A CDN: the owner's rule bundles every asset locally.

## D30 — Overrides the engine would reinterpret are refused (2026-12-01)

Decision: Extends D23 and D24 with three rules tied to PrusaSlicer 2.9.7 (`handle_legacy` in
`PrintConfig.cpp`), all in `domain/presets.py`:
- the legacy keys `octoprint_apikey`, `octoprint_host` and `octoprint_cafile` are denied like the
  print host keys (dropped from presets on read, refused as overrides, never written or returned);
- a `fill_density` override must end with `%` (`invalid_parameter_value` otherwise);
- the exact values `perimeter_acceleration = 25`, `infill_acceleration = 50` and
  `skirt_height = -1` are refused as overrides (`invalid_parameter_value`).
The other legacy rewrites are already refused by the schema (closed enums, keys not in the schema);
a test checks it. Review this list when the engine changes (D3).

Why: Found by an independent check on 2026-12-01 (bugs B1, B2, B5). The engine maps the
`octoprint_*` names to the print host keys, so an old bundle could carry an API key into the job
config. It multiplies a `fill_density` without `%` by 100 (`1` prints solid). It silently rewrites
the three exact values (accelerations to 0, `skirt_height = -1` to `draft_shield = enabled`).
Owner's choice on 2026-12-01: refuse rather than convert.

Alternatives rejected:

- Add the `%` to `fill_density` automatically: changes the value without telling the caller.
- Accept the rewritten values and document them: the G-code would differ from what was asked.

## D31 — Machine limit overrides stay accepted by the API (2026-12-01)

Decision: The backend keeps accepting overrides of the machine limit keys (`machine_max_*` and the
other `s_Preset_machine_limits_options`) like any other preset key (D23). The page does not offer
them (owner's choice for the UI).

Why: Owner's choice on 2026-12-01, after an independent check pointed out that the UI and the API
differ here. D23 lets users change every parameter; the UI only chooses what it shows.

Alternatives rejected:

- Refuse them as `parameter_not_allowed`: narrows D23 for keys that are not a security risk.

## D32 — Threat model during development: trusted LAN, good-faith users (2026-12-01)

Decision: Until the app is made publishable, it runs only on a LAN (or behind a VPN, D10) used by
people the owner trusts, some of them not technical. Reviews and independent verifications fix
every bug that a good-faith user could hit and that breaks the program or produces a wrong print.
Security weaknesses that matter only if the app is exposed online or attacked on purpose are not
fixed now: they are recorded in `private/security-backlog.md` (gitignored, never committed) with
how they could be abused and a fix idea, and fixed before publication. Making the app publishable
(P6 and later, with D10 revisited) includes several security audit rounds that start from that
backlog. Do not break: the security boundaries that protect good-faith users stay (D23 denied keys,
D24 value validation, D25 plain-text G-code, D26 and the log privacy rules).

Why: Owner's choice on 2026-12-01. Edge cases that need a malicious actor cost time now and do
not change what a trusted LAN user experiences; recording them keeps them from being lost.

Alternatives rejected:

- Fix every security edge case found now: slows the prototypes for threats outside the current
  deployment.
- Ignore them until publication: they would be rediscovered or forgotten.
- Keep the backlog in the public repo: it would list open weaknesses of running installations.

## D33 — `first_layer_height` in percent is left to the engine (2026-12-01)

Decision: A `first_layer_height` override with `%` is accepted by the backend like any valid
float-or-percent value (D24). The engine refuses it (measured: 50 % and 150 % with a 0.4 mm nozzle give
`First layer height can't be greater than nozzle diameter`, docs/ENGINE.md §3.8) and the page shows
that reason (D26).

Why: Owner's choice on 2026-12-01: no wrong print can result, and the engine's message names the
setting.

Alternatives rejected:

- Refuse `%` for `first_layer_height` in the backend with a translated error: one more special
  case for a value the engine already refuses.

## D34 — Two setting modes in the UI: Simple and Advanced (2026-12-01)

Decision: The web UI has two setting modes. Simple shows PrusaSlicer's Simple settings. Advanced shows
PrusaSlicer's Advanced and Expert settings as well: the two desktop modes are merged. The design brief is
[`docs/design/claude-design-brief.md`](docs/design/claude-design-brief.md).

Why: Owner's choice on 2026-12-01.

Alternatives rejected:

- Three modes as in the desktop program: the owner wants the two upper ones merged.

## D35 — Quick settings and editing scope of the UI (2026-12-01)

Decision:
- Six quick settings on the main screen: layer height, infill, walls and shells, supports, brim,
  temperatures (nozzle and bed, first and other layers: four values in one item). Their keys are in the
  design brief (D34). They are shown in both modes, including the support style, which is not a
  PrusaSlicer Simple setting.
- Simple mode also has a screen with all Simple settings.
- Advanced mode includes the filament, print and printer settings and the custom G-code pages; the printer
  settings are a separate section.
- Changes are valid for the current slice only; nothing is saved to a preset.

Why: Owner's choice on 2026-12-01.

Alternatives rejected:

- Seam position as a quick setting: the owner removed it.
- Nozzle and bed temperature as two quick settings: the owner wants one item, even with four values.
- Saving changes as presets: not wanted now.

## D36 — Turning supports on also turns on automatic supports (2026-12-01)

Decision: When the user turns supports on in the UI and the preset has `support_material_auto` off, the
UI also turns `support_material_auto` on. To test when it is built: a 3MF that already carries painted
supports.

Why: Owner's choice on 2026-12-01. With automatic supports off, supports appear only where they are
enforced by hand, and the app has no tool to paint them.

Alternatives rejected:

- Keep the preset value: the switch could turn supports on and produce none.

## D37 — Visual design: dark graphite with one amber accent (2026-12-01)

Decision: The UI is dark graphite with a single accent, amber `#FFC53D`. Tokens and rules are in
[`docs/design/ui-guidelines.md`](docs/design/ui-guidelines.md); the screens in `docs/design/mockups/`
are the visual reference. Colours are design tokens. A plum theme with magenta accent is kept in the
mockups as a possible later alternative; only the amber theme is built now.

Why: Owner's choice after seven rounds of mockups.

Alternatives rejected:

- Two accents, or a separate colour for changed values: the owner wants one accent.
- Lime, teal, azure, violet, magenta and orange on graphite: amber was preferred.
- Pure black backgrounds: the owner dislikes them.
- Building both themes now: not wanted yet.

## D38 — Quick settings are the main interface; modes belong to the settings screen (2026-12-01)

Decision: The main screen is called Quick settings and shows the six items of D35; it has no
Simple/Advanced toggle. One settings screen has that toggle (D34). Desktop keeps the layout of a
traditional slicer; mobile uses the plate with a bottom sheet. Amends D35: the quick settings are not
"shown in both modes", and there is no separate screen for Simple only.

Why: Owner's choice: the quick settings are the interface used most, not a mode.

Alternatives rejected:

- A Simple/Advanced toggle on the main screen: the earlier mockups, replaced.

## D39 — Settings is a full page; the Printer tab warns (2026-12-01)

Decision: Settings opens as a full page on desktop and mobile. Print, Filament and Printer are tabs;
the Printer tab is set apart and always shows a warning that a wrong value can cause trouble on the
machine.

Why: Owner's choice: room for 336 entries, and no extra step to edit printer values.

Alternatives rejected:

- A side panel over the plate: too narrow.
- A read-only Printer tab to unlock, or a separate entry point: more steps for little protection.

## D40 — Mobile sheet tabs and readable choice lists (2026-12-01)

Decision: The mobile main sheet has the tabs Presets, Quick settings and Objects. Choice settings are
drop-down lists with readable English and Italian labels, never raw keys.

Why: Owner's choice. The round 7 mockups lack the presets and objects on mobile and show raw keys.

Alternatives rejected:

- Buttons on the plate, or separate screens, for presets and objects.
- Showing the `.ini` keys as values.

## D41 — Greyed-out fields follow the desktop rules exactly (2026-12-01)

Decision: Which fields are greyed out follows the design brief, without additions. With supports off
and no raft, for example, "Support on build plate only", "Auto generated supports", the enforce layers
and the raft first layer settings stay editable.

Why: Owner's choice: the rules come from the desktop program.

Alternatives rejected:

- Greying out more support fields: differs from the desktop program, and enforce layers matters
  exactly when supports are off.

## D42 — Authentication and audit rounds wait for a later "publishable" phase (2026-12-01)

Decision: P6 ships without authentication; the app stays LAN/VPN only. Authentication and the
security audit rounds of D32 belong to a later phase that makes the app publishable, planned after
P6. Amends D10, which asked to revisit this at the start of P6.

Why: Owner's choice on 2026-12-01: P6 is the new interface.

Alternatives rejected:

- A single password from an environment variable in P6: more backend work and tests in a UI phase.
- Full authentication and audit in P6: a much longer phase.

## D43 — Frontend built with Vite, TypeScript and Preact (2026-12-01)

Decision: The frontend is written in strict TypeScript with Preact and signals, built by Vite;
three.js comes from npm. Node is used only in a Docker build stage and in CI: the app image still
serves static files. Dependencies are locked (`package-lock.json`) and updated by Dependabot.
Supersedes D29 (no build step, vendored three.js). Versions:
[`docs/research/2026-12-01-p6-stack.md`](docs/research/2026-12-01-p6-stack.md).

Why: Owner's choice on 2026-12-01. About 336 reactive settings, dialogs and two layouts are too
much for hand-written DOM code; types catch errors against the API and the settings catalogue.

Alternatives rejected:

- Vite and TypeScript without a framework: more code for the same behaviour.
- No build step: no types, and three.js stays vendored by hand.

## D44 — Dark theme only (2026-12-01)

Decision: The UI has only the dark theme of D37, with `color-scheme: dark`. The light theme of the
prototype is removed.

Why: Owner's choice on 2026-12-01; the design draws no light variant.

Alternatives rejected:

- Keep a light theme: every token would need an undesigned light value.

## D45 — PWA over HTTPS, plain web UI over LAN HTTP (2026-12-01)

Decision: The same build works both ways. Reached by IP over plain HTTP on the LAN it is a normal
web page and registers no service worker; behind an HTTPS reverse proxy it is an installable PWA
with a service worker. All URLs are relative, so a proxy subpath also works. The service worker
never caches `/api/`.

Why: Owner's choice on 2026-12-01. Browsers allow installation and service workers only in secure
contexts (research log 2026-12-01-p6-stack §3).

Alternatives rejected:

- Require HTTPS: breaks direct access by IP.
- No PWA: the owner wants it behind the proxy.

## D46 — Settings catalogue generated, dependency rules written by hand (2026-12-01)

Decision: A script generates the UI settings catalogue (tab, page, group, order, mode, type, unit,
limits, enum values) and the English and Italian labels from
`docs/design/prusaslicer-parameters.csv`, the option schema (D24) and the PrusaSlicer 2.9.7 sources
(choice labels, official Italian translation). Generated files are committed and never edited by
hand. The dependency rules (greyed fields, forced changes) are transcribed by hand from the design
brief into one rules module, with a test per rule.

Why: 336 settings cannot be kept in step by hand; the rules exist only as prose tables. The app is
AGPL-3.0 like PrusaSlicer (D4), so its labels may be reused. This extends D24: the schema still
holds no display text; the labels live in the UI translation files (D18).

Alternatives rejected:

- Hand-written metadata: drifts from the engine at every upgrade.
- Serve the metadata from the backend: couples the replaceable frontend (D2) to new endpoints.

## D47 — Invalid values are shown, never corrected; confirmations follow the desktop (2026-12-01)

Decision:
- A typed value that is not valid (not a number, out of range, wrong form) stays as typed, shows an
  error with the valid range, and blocks slicing until fixed. The UI never clamps or rewrites it,
  and has no "Do you mean X%?" prompt.
- The confirmations of the design brief §3 appear on every change that creates the forbidden
  combination, including a later change while spiral vase is already on, as in the desktop program.

Why: Owner's choice on 2026-12-01: the server refuses values and never adjusts them; the rules come
from the desktop program (D41).

Alternatives rejected:

- Clamp like the desktop program: changes a value the user did not choose.
- Ask about spiral vase only when it is switched on: allows an inconsistent job.

## D48 — The current job is resumed after a reload (2026-12-01)

Decision: The browser keeps the current job id and its preset ids in `localStorage`. Reopening the
app returns to the plate or the preview while the job exists on the server (retention, D16), and
silently starts fresh when it does not.

Why: Owner's choice on 2026-12-01: phones close background tabs. No personal data is stored.

Alternatives rejected:

- Start from zero on every load: the upload and the changes are lost.
- A job list on the server: a feature nobody asked for.

## D49 — What P6 does not build (2026-12-01)

Decision: Drawn or mentioned, but not built: "Slice & print" in one tap; printer status in the
header; cancelling a slice; adding or removing models in an existing job; the preview top view and
the moves slider; setting tooltips; dedicated editors for custom values. `bed_shape`,
`compatible_printers`, `gcode_substitutions` and the ramming parameters are edited as the raw
`.ini` text, validated by the backend; custom G-code is a multi-line field that the UI converts to
the `.ini` escapes. Specifications win over mockups: a drawn control is not a feature.

Why: Owner's choice on 2026-12-01.

Alternatives rejected:

- Build the mockup controls that need new API endpoints: not wanted now.

## D50 — Numbers use a dot in every language (2026-12-02)

Decision: Every number the app shows is written with a dot as decimal separator and no thousands
separator, in English and Italian: the fields, the quick-setting tiles, dialogs, the changes list
and the estimates (`0.2 mm`, `38.3 g`, `20%`). Only the words (units such as h and min, texts)
follow the language. A percent sign follows the number without a space. Italian text is a lazily
loaded chunk: an English user does not download it.

Why: Owner's choice on 2026-12-02, after a review found `0.2` in fields next to `0,20 mm` in
tiles. The dot is what the `.ini` and the fields hold, so what is shown is what is stored, and
there is no `1,000` ambiguity (D47).

Alternatives rejected:

- Comma in the fields too: needs a stricter parser and brings back the `1,000` ambiguity.
- Keep fields and display texts apart: the inconsistency the owner reported.

## D51 — Dropped mockup features: one-tap "Slice & print", printer status, preview top view (2026-12-02)

Decision: "Slice & print" in one tap, the printer status in the header and the preview top view
with the moves slider are dropped: no later phase builds them unless the owner asks again. The
other D49 items (cancelling a slice, adding or removing models in a job, setting tooltips,
dedicated editors for custom values) stay open, not planned. Amends D49.

Why: Owner's choice on 2026-12-02 while planning P7.

Alternatives rejected:

- Keep them as open items: they would be re-proposed at each planning.

## D52 — Single-user login from the environment (2026-12-02)

Decision: The app has one user. `AUTH_USERNAME` and `AUTH_PASSWORD` (or `AUTH_USERNAME_FILE` and
`AUTH_PASSWORD_FILE` for Docker secrets; setting both forms of one value is an error) are read at
container creation like every setting (D16). The password is changed only there: edit the value
and recreate the container. Without valid credentials the app does not crash and does not open:
every API call except the healthcheck and the session state answers `auth_not_configured`, and
the page explains which variables to set. A password shorter than 12 characters only adds a
warning (log and page). Every `/api/` call except `/api/health` and the session endpoints needs a
session.

- Login compares username and password in constant time. Five failures in a row lock the login
  for 30 s; each further failure doubles the lock, up to 15 min; a success resets it. The lock is
  global, not per address: behind a reverse proxy every client has the proxy's address.
- Sessions live in memory with random tokens: a restart or a recreated container logs everyone
  out, which also ends old sessions after a password change. A session lasts 30 days from login;
  at most 50 are kept (the oldest goes).
- Cookie `pocketslicer_session`: `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age` 30 days
  (iOS web apps lose cookies without an expiry, research 2026-12-02-p7-auth §3), `Secure` when the
  request came over HTTPS (scheme or `X-Forwarded-Proto`).
- Logs record login outcomes only (success, failure, lock), never the username or password.

Supersedes D10 and D42 for authentication. Deviation from the owner's rule "a dev-only auth bypass
must make the server refuse to start": there is no bypass; the missing-credentials state blocks
the app instead of stopping it, as D16 requires for configuration errors.

Why: Owner's choice on 2026-12-02. One trusted user (D32) needs no user management; the
environment keeps the configuration in one place (D16) and needs no persistent credential store.

Alternatives rejected:

- Credentials set in the page at first start: someone else on the LAN could set them first, and a
  persistent credential file would break D16.
- Several users with roles: no need for one owner.
- Sessions that survive restarts (signing key from the environment): one more secret to manage
  for a rare event.
- Lock per client address: meaningless behind a proxy.

## D53 — Login over plain HTTP allowed with a warning; HTTPS through the reverse proxy (2026-12-02)

Decision: Login works over `http://<IP>:<port>` (D45) and the login screen then shows a fixed
warning that the connection is not encrypted and that the HTTPS address should be used. The
recommended setup is HTTPS through the owner's reverse proxy. The app does not hash or encrypt the
password in the browser and serves no TLS itself.

Why: Owner's choice on 2026-12-02 (options 1 + 5 of the planning). Without TLS the session
cookie can be read on the network anyway, so protecting only the password brings little; an
active attacker can replace the page's code (research 2026-12-02-p7-auth §2).

Alternatives rejected:

- Hashing or encrypting the password in the browser: protects almost nothing, and `crypto.subtle`
  is missing over HTTP.
- SRP or OPAQUE challenge-response: protects only the password, not the session; a crypto library
  and protocol to maintain.
- TLS served by the app: certificate handling, browser warnings with self-signed certificates.
- Login only over HTTPS: breaks direct access by IP.

## D54 — Security audit rounds move to a later phase (2026-12-02)

Decision: The several security audit rounds of D32 are not part of P7; a later phase plans them.
P7 fixes the backlog items it lists. The rest of D32 (threat model, private backlog) stays.
Amends D32 and D42.

Why: Owner's choice on 2026-12-02.

Alternatives rejected:

- Audit rounds inside P7: a much longer phase.

## D55 — Request hardening, limits and accepted risks (2026-12-02)

Decision:

- Requests that change data (`POST`, `PUT`, `PATCH`, `DELETE` on `/api/`) are refused with
  `cross_origin` when `Sec-Fetch-Site` is present and is not `same-origin` or `none`; when it is
  missing (browsers before 2023), when `Origin` is present and its host differs from the request
  host (`X-Forwarded-Host` first). Requests without either header (scripts, curl) still need the
  session.
- Optional `ALLOWED_HOSTS` (comma separated host names): when set, other `Host` values get
  `host_not_allowed`; the healthcheck is always allowed. Unset by default: the session cookie
  already defeats DNS rebinding (the rebound origin has no cookie).
- Every answer carries `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY`, a `Permissions-Policy` and the CSP `default-src 'self'; base-uri 'none';
  object-src 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data: blob:;
  worker-src 'self' blob:`. No inline scripts or styles; styles set by code use the CSSOM
  (research 2026-12-02-p7-auth §4).
- JSON request bodies are capped at 1 MiB and need a `Content-Length`; a setting value at
  16384 characters (was 65536); a job at 500 changed settings (was 1000).
- `MAX_DATA_MB` (default 5120) caps the job data on disk: new jobs and slices are refused with
  `storage_full` above it.
- An uploaded 3MF is opened before the engine sees it: more than 10000 entries or more than
  512 MiB uncompressed is refused (`model_too_complex`); the engine's model part is read up to
  512 MiB (was 1 GiB).
- The service worker's cache is named after the build and caches only the build's own hashed
  files, listed at build time.
- Accepted risks, documented in SECURITY.md: custom G-code stays free text (the one user is
  trusted, as in any slicer); the global login lock lets someone on the network keep the owner
  locked out (only by sending wrong passwords); no rate limit per client beyond the login.

Why: Owner's choice on 2026-12-02 (P7 plan, items A4–A8). Closes backlog items S2, S3, S5–S10,
S12–S15; S1 is closed by D52 and S4 is accepted.

Alternatives rejected:

- CSRF tokens: `SameSite=Strict`, Fetch Metadata and the Origin check cover the same cases with
  no client state.
- A required `ALLOWED_HOSTS`: one more mandatory setting for a threat the cookie already blocks.
- Rate limits per client: one trusted user; behind a proxy every client shares one address.
