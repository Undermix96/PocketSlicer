# PocketSlicer

> **Work in progress.** Nothing usable yet.

A self-hosted, mobile-first web slicer. Upload STL/3MF files from your phone, pick a profile, slice, and send the G-code to a Klipper printer via Moonraker. Under the hood it runs the console (CLI) build of the PrusaSlicer engine in Docker. There is no remote desktop and no cloud.

PocketSlicer is an independent project. It is **not affiliated with or endorsed by Prusa Research**. "PrusaSlicer" and "Prusa" belong to their respective owner and are used here only to name the engine.

## Privacy

- Everything runs on your own server. No cloud services, no telemetry, no trackers.
- Models and G-code stay on your server and your Moonraker instance.

## Status

| Phase | Content |
| --- | --- |
| P0 Bootstrap | Repo, docs, decisions |
| P1 Engine feasibility | PrusaSlicer 2.9.7 console build in Docker. amd64 image built and smoke-tested, awaiting owner verification ([`docs/ENGINE.md`](docs/ENGINE.md)) |
| P2 Prototype 1 | Profile, upload, slice, send to Moonraker |
| P3 Release pipeline | Manual CI, multi-arch images on GHCR |
| P4–P6 | Parameter overrides, browser previews, polished PWA |

Detailed progress is tracked outside the repo. Decisions are in [`DECISIONS.md`](DECISIONS.md).

## Setup

TBD (available after P2).

## Structure

| Path | Contents |
| --- | --- |
| `engine/` | PrusaSlicer console engine image: Dockerfile, build guide, smoke test |
| `scripts/` | Lint checks shared by CI and local runs, pre-commit secret scan |
| `docs/` | Handoff, technical notes, research log, risk register |
| `DECISIONS.md` | Architectural decisions `D<n>` |
| `CLAUDE.md` | Where project information lives, rules for AI-assisted work |
| `LICENSE` | AGPL-3.0 text |

## Security

There is **no authentication yet** (see D10). Run it only on your LAN or behind a VPN, and never expose it to the internet.

## Docs

- [`DECISIONS.md`](DECISIONS.md): decisions and their reasons
- [`docs/HANDOFF.md`](docs/HANDOFF.md): original project handoff (Italian)
- [`docs/TECH_NOTES.md`](docs/TECH_NOTES.md): build, CLI and Moonraker notes (Italian)
- [`docs/research/`](docs/research/): checked facts with sources and dates
- [`docs/RISKS.md`](docs/RISKS.md): risk register
- [`docs/ENGINE.md`](docs/ENGINE.md): engine build and measured CLI behaviour

## License

PocketSlicer is licensed under the [GNU Affero General Public License v3.0 or later](LICENSE) (`AGPL-3.0-or-later`). Copyright (c) 2026 Undermix96.

The published Docker images also contain PrusaSlicer, which is AGPL-3.0 (Prusa Research, based on Slic3r by Alessandro Ranellucci), and its statically linked dependencies under their own licenses. The source for each image is the matching tag of this repo plus the source tarball attached to its GitHub Release (D8).
