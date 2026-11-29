# Research log — 2026-11-29 (planning session)

Facts checked during the planning session of 2026-11-29, so they do not have to be looked up again.
Each item says where it comes from and whether it was **verified** (read on the primary source that
day) or is an **estimate / interpretation**. Decisions taken on these facts are in
[`../../DECISIONS.md`](../../DECISIONS.md); older notes are in [`../TECH_NOTES.md`](../TECH_NOTES.md).

Re-check anything here before relying on it after a few months: versions, runner specs and docs change.

## 1. PrusaSlicer license (verified 2026-11-29)

| Fact | Source |
|---|---|
| `LICENSE` on tag `version_2.9.7` is "GNU AFFERO GENERAL PUBLIC LICENSE, Version 3, 19 November 2007" | https://raw.githubusercontent.com/prusa3d/PrusaSlicer/version_2.9.7/LICENSE |
| README: "PrusaSlicer is licensed under the GNU Affero General Public License, version 3." It is based on Slic3r by Alessandro Ranellucci | https://raw.githubusercontent.com/prusa3d/PrusaSlicer/version_2.9.7/README.md |
| Source file headers say "PrusaSlicer is released under the terms of the AGPLv3 or higher" (e.g. `src/libslic3r/Print.cpp` line 21) | https://raw.githubusercontent.com/prusa3d/PrusaSlicer/version_2.9.7/src/libslic3r/Print.cpp |

The README says only "version 3", but the file headers say "AGPLv3 or higher": PrusaSlicer is effectively `AGPL-3.0-or-later`.

## 2. PrusaSlicer 2.9.7 `deps/` packages (verified 2026-11-29)

Folder listing of https://github.com/prusa3d/PrusaSlicer/tree/version_2.9.7/deps. Each subfolder name
has a leading `+`:

`+Blosc`, `+Boost`, `+CGAL`, `+CURL`, `+Catch2`, `+Cereal`, `+EXPAT`, `+Eigen`, `+GLEW`, `+GMP`,
`+JPEG`, `+LibBGCode`, `+MPFR`, `+NLopt`, `+NanoSVG`, `+OCCT`, `+OpenCSG`, `+OpenEXR`, `+OpenSSL`,
`+OpenVDB`, `+PNG`, `+Qhull`, `+TBB`, `+ZLIB`, `+heatshrink`, `+json`, `+wxWidgets`, `+z3`.

Plus `CMakeLists.txt`, `CMakePresets.json`, `README.md`, `autobuild.cmake`.

- **Not yet known:** the minimum set needed for the console build. Probably GUI-only: `+wxWidgets`,
  `+GLEW`, `+OpenCSG`. `+Catch2` is for tests. To be confirmed in P1 against `deps/CMakeLists.txt`.
- `deps/CGAL/CGAL.cmake` returned 404 because the folder is `+CGAL`. The CGAL version was not read.

## 3. GitHub-hosted runners (verified 2026-11-29)

Sources: https://docs.github.com/en/actions/reference/runners/github-hosted-runners and
https://docs.github.com/en/actions/reference/limits.

| Runner (public repos) | vCPU | RAM | SSD | Labels |
|---|---|---|---|---|
| Linux x64 | 4 | 16 GB | 14 GB | `ubuntu-latest`, `ubuntu-24.04`, `ubuntu-22.04`, `ubuntu-26.04` |
| Linux arm64 | 4 | 16 GB | 14 GB | `ubuntu-24.04-arm`, `ubuntu-22.04-arm`, `ubuntu-26.04-arm` |

- "Use of the standard GitHub-hosted runners is free and unlimited on public repositories."
- Job execution time: 6 hours maximum per job. A workflow run can last up to 35 days.
- `ubuntu-slim` (1 CPU, 5 GB) has a 15-minute job timeout, so it cannot be used for builds.
- **Risk:** 14 GB of SSD is probably too little for deps + slicer (estimate, not measured). Free the
  runner disk first and measure in P3.
- **Not yet known:** the size of the GitHub Actions cache. A limit of 10 GB per repo was quoted from
  memory and not checked.

## 4. Python version (verified 2026-11-29)

https://www.python.org/downloads/: the latest stable release is **3.15.2** (2026-10-25). 3.15 is in
"bugfix", 3.16 is a pre-release. `.python-version` is set to `3.15`.

## 5. AGPL-3.0: what it means for PocketSlicer (interpretation, not legal advice)

This is our reading of AGPL-3.0 and of the FSF FAQ. The FAQ was not re-read on 2026-11-29.
Before the first public image release, a quick check by someone competent is advisable.

Distributing the PrusaSlicer binary inside a public image:
- is allowed (§6), provided the Corresponding Source is available;
- needs the AGPL text shipped next to the binary;
- needs a clear pointer to the source;
- under §6(d), source hosted on a third-party server is acceptable only if we *ensure* it stays
  available. We cannot guarantee that for upstream URLs, so each release attaches a tarball of the
  PrusaSlicer and static-deps **sources** (D8).

The network clause (§13) applies only to *modified* versions that users interact with remotely. We
do not patch PrusaSlicer. A "Source" link in the UI is cheap and helps forks comply.

| Topic | MIT (rejected) | AGPL-3.0-or-later (chosen, D4) |
|---|---|---|
| Obligations for the PrusaSlicer binary | Same | Same |
| Copying or adapting PrusaSlicer code | Not allowed | Allowed |
| Linking `libslic3r` | Would force a relicense | Allowed |
| Use as-is (including commercial use and self-hosting) | Free | Free |
| Modified version offered over a network | Can stay closed | Source must be offered to its users |
| Forks | Can go proprietary | Stay AGPL |
| Relicensing later | Easy | Needs every contributor's consent |
| Corporate adoption | Easy | Some companies forbid AGPL |

Other notes:
- The FSF considers a separate program called through the command line to be "aggregation". This
  was the reason MIT would have been possible.
- Libraries we plan to use, such as three.js and FastAPI (both MIT), are compatible with AGPL.
- The static deps have their own licenses (for example CGAL GPL/LGPL, OCCT LGPL, OpenSSL Apache-2.0).
  Prusa's own releases use the same model. The individual licenses were **not** checked.

## 6. Trademark (unverified)

"Prusa" and "PrusaSlicer" are trademarks of Prusa Research. Prusa's trademark policy was **not**
read. Our approach is no "Prusa" in the project name or logo, only a descriptive "uses the
PrusaSlicer engine" (D11).

## 7. Hosts (stated by the user, 2026-11-29; not measured)

| Host | Role | Resources (from memory) |
|---|---|---|
| Debian 13 x86 server | Production Docker; also where engine test builds run (D6) | i5-10600 (6 cores / 12 threads), 32 GB RAM, about 10 GB free (VMs and other containers run there) |
| Windows 11 Pro VM | Test Docker; Claude works here | 4 or 6 vCPU, about 8 GB RAM |

- Build parallelism for the engine on Debian: `JOBS=3`. This is an estimate based on 1.5–2 GB per
  compile job and the shared host.
- Docker Desktop on WSL2 limits memory by default. Raise `memory=` in `.wslconfig` if needed.
- Both hosts are x86, so local tests are amd64 only (D9).

## 8. Estimates still to measure (P1/P3)

| Item | Estimate | Source of estimate |
|---|---|---|
| deps + slicer build time | from 30 min to more than 1–2 h | TECH_NOTES, not measured |
| RAM per compile job | 1.5–2 GB | TECH_NOTES, not official |
| Static binary + `resources/` size | maybe more than 100 MB | guess. It matters because GitHub rejects files over 100 MB, which is why no binaries go in the GitHub repo (GitHub, not git, rejects them) |
| Source tarball (PrusaSlicer + deps) | unknown | measure in P1. Must fit the GitHub Release asset limit, believed to be 2 GB per file (from memory, not checked) |
