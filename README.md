# PocketSlicer

> **Work in progress.** Presets, quick settings and every PrusaSlicer setting, a 3D view of the plate, a per-layer G-code view and sending to Moonraker work, in a mobile-first dark UI that can be installed as an app, behind a single-user login. Keep it on your home network or VPN: security audits are still to come.

A self-hosted, mobile-first web slicer. Upload STL/3MF files from your phone, pick printer, filament and print presets, change the common settings if needed, slice, and send the G-code to a Klipper printer via Moonraker. Under the hood it runs the console (CLI) build of the PrusaSlicer engine in Docker. There is no remote desktop and no cloud.

PocketSlicer is an independent project. It is **not affiliated with or endorsed by Prusa Research**. "PrusaSlicer" and "Prusa" belong to their respective owner and are used here only to name the engine.

## Privacy

- Everything runs on your own server. No cloud services, no telemetry, no trackers.
- Models and G-code stay on your server and your Moonraker instance.

## Status

| Phase | Content |
| --- | --- |
| P0 Bootstrap | Repo, docs, decisions |
| P1 Engine feasibility | Done: PrusaSlicer 2.9.7 console build in Docker, smoke-tested ([`docs/ENGINE.md`](docs/ENGINE.md)) |
| P2 Prototype 1 | Done: profile, upload, slice, Upload / Upload and print to Moonraker, verified on a real printer |
| P3 Release pipeline | Done: manual CI, multi-arch images on GHCR, first release `2026.11.30-b1` |
| P4 Prototype 2 | Done: separate printer, filament and print presets from a PrusaSlicer config bundle; the common settings can be changed per slice; verified on a real printer |
| P5 Prototype 3 | Done: the app arranges the plate and shows it in 3D before slicing; a light per-layer G-code view after slicing |
| P6 Prototype 4 | Built, owner phone check pending: new web app (quick settings, a full settings page with Simple and Advanced modes, preview and send, dark theme, English and Italian, installable PWA) |
| P7 Publishable | Built, owner check pending: single-user login from the environment, cross-origin protection, security headers, upload and disk limits (D52–D55). Security audit rounds come later (D54) |

Detailed progress is tracked outside the repo. Decisions are in [`DECISIONS.md`](DECISIONS.md).

## Setup

Requirements: Docker with Compose, on amd64 or arm64, and a Klipper printer with Moonraker (optional:
without it you can still slice and download G-code).

1. Create a folder and get the two example files from this repository:
   `compose.example.yaml` (save it as `compose.yaml`) and `.env.example` (save it as `.env`).
2. Edit `.env`: set `AUTH_USERNAME` and `AUTH_PASSWORD` (the single user's login, D52; 12 or more
   characters) and `MOONRAKER_URL` (the address Mainsail or Fluidd uses). Every setting is
   explained in the file. All per-installation settings live there (D16). Without a username and
   password the page only explains what to set. To change the password, change it in `.env` and
   recreate the container (`docker compose up -d`); everyone is logged out. With Docker secrets,
   use `AUTH_PASSWORD_FILE` instead (see `compose.example.yaml`).
3. Create a `profiles` folder next to `compose.yaml` and put a PrusaSlicer **config bundle** in it:
   in PrusaSlicer desktop, *File > Export > Export Config Bundle* writes one `.ini` with all your
   printer, filament and print presets (D22). Notes:
   - Only your own (user) presets are exported. If you use a built-in system preset directly, save a
     copy of it as your own preset first.
   - Use the plain *Export Config Bundle*, not the variant with physical printers. PocketSlicer
     ignores physical printers and print host settings (they can hold passwords and API keys), and
     never runs post-processing scripts (D23).
   - A single-file *Export Config* (used before P4) is no longer read: the page shows a warning.
   - Several bundles can sit in the folder; changes are picked up when the page is reloaded.
4. Start it:

   ```bash
   docker compose pull
   docker compose up -d
   ```

5. Open the app and log in. **Recommended: HTTPS through a reverse proxy**, for example
   `https://slicer.example.lan` or a subpath such as `https://example.lan/slicer/`. Only there can
   it be installed as an app (PWA) on a phone (D45), and only there are the password and the session
   encrypted on the network. `http://<server>:8080` also works as a normal web page, with a warning
   on the login screen: over plain HTTP others on the network can read the password and the session
   (D53). The proxy must forward the original `Host` (or `X-Forwarded-Host`), or every change is
   refused as `cross_origin` (see [`SECURITY.md`](SECURITY.md)). An installed iOS app keeps its own login, separate from Safari: log in once inside it. Do
   not expose the app to the internet.

Images: `ghcr.io/undermix96/pocketslicer` (tags `YYYY.MM.DD-b<n>` and `latest`, amd64 and arm64).
Each [release](https://github.com/Undermix96/PocketSlicer/releases) lists its image digests and
attaches the engine source.

## Structure

| Path | Contents |
| --- | --- |
| `src/pocketslicer/` | Backend (FastAPI): REST API, slicing jobs, Moonraker |
| `frontend/` | Web app (TypeScript, Preact, Vite; English and Italian; installable PWA over HTTPS) |
| `tests/` | Unit, API and end-to-end tests |
| `Dockerfile`, `compose.example.yaml`, `.env.example` | App image and example deployment |
| `engine/` | PrusaSlicer console engine image: Dockerfile, build guide, smoke test |
| `scripts/` | Lint checks shared by CI and local runs, pre-commit secret scan |
| `docs/` | Handoff, technical notes, research log, risk register, UI design (`docs/design/`) |
| `DECISIONS.md` | Architectural decisions `D<n>` |
| `CLAUDE.md` | Where project information lives, rules for AI-assisted work |
| `LICENSE` | AGPL-3.0 text |

## Security

A single-user login protects every action (D52), writes from other sites are refused and the page sends strict security headers (D55). Use HTTPS through a reverse proxy: over plain HTTP the password and the session are not encrypted (D53). The app has not had its security audits yet (D54): keep it on your LAN or behind a VPN and never expose it to the internet. Details, accepted risks and how to report a vulnerability: [`SECURITY.md`](SECURITY.md).

## Docs

- [`DECISIONS.md`](DECISIONS.md): decisions and their reasons
- [`docs/HANDOFF.md`](docs/HANDOFF.md): original project handoff (Italian)
- [`docs/TECH_NOTES.md`](docs/TECH_NOTES.md): build, CLI and Moonraker notes (Italian)
- [`docs/research/`](docs/research/): checked facts with sources and dates
- [`docs/design/`](docs/design/README.md): UI design: guidelines, mockups, settings brief and parameter reference
- [`docs/RISKS.md`](docs/RISKS.md): risk register
- [`docs/ENGINE.md`](docs/ENGINE.md): engine build and measured CLI behaviour

## License

PocketSlicer is licensed under the [GNU Affero General Public License v3.0 or later](LICENSE) (`AGPL-3.0-or-later`). Copyright (c) 2026 Undermix96.

The published Docker images also contain PrusaSlicer, which is AGPL-3.0 (Prusa Research, based on Slic3r by Alessandro Ranellucci), and its statically linked dependencies under their own licenses. The source for each image is the matching tag of this repo plus the source tarball attached to its GitHub Release (D8).
