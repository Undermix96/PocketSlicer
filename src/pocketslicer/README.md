# pocketslicer (backend)

FastAPI backend of PocketSlicer: REST API, background slicing, sending to Moonraker.
Decisions: D12 (engine as a CLI subprocess), D16 (configuration from the environment),
D17 (Python 3.15 via uv), D18 (stable error codes, UI translations), D22-D24 (presets and overrides),
D27 (the app arranges the plate), D28 (binary viewer data). Engine facts: `docs/ENGINE.md`.

| Module | Contents |
| --- | --- |
| `domain/` | Pure rules, no I/O: job states and error codes, CLI arguments and result classification (R11), G-code statistics, safe file names, config bundle presets and job config merge (`presets.py`, D22, D23), override value checks (`options.py`, D24), plate parsing, arrangement and viewer mesh (`plate.py`, D27), G-code preview (`gcode_preview.py`, D28) |
| `data/option_schema.json` | **Generated** option schema (types, enum values, limits, preset keys) from the PrusaSlicer source at the pinned tag (D24). Never edit by hand: regenerate with `tools/option_schema_gen.py` when the engine changes |
| `option_schema.py` | Loads the packaged schema |
| `tools/` | Developer tools run by hand, not by the app: the schema generator |
| `ports.py` | Interfaces: `SlicerEngine`, `PrinterHost` |
| `adapters/prusaslicer_cli.py` | PrusaSlicer 2.9.7 console binary as a subprocess |
| `adapters/moonraker.py` | Moonraker file upload (`/server/files/upload`) |
| `config.py` | Environment variables → `Settings` with warning codes, never a crash |
| `plates.py` | Job plate files: arranges the engine's 3MF, writes the plate and the cached viewer files (D27, D28) |
| `store.py` | Jobs in memory, files under `<DATA_DIR>/jobs/<id>/`, retention cleanup |
| `worker.py` | One engine task at a time, in order (prepare the plate, or slice it); bounded by `MAX_QUEUED_JOBS` |
| `api.py` | REST API (`/api/...`), JSON errors `{"error": code}`, static frontend; the middleware checks host, origin, session and body size, and adds the security headers (D52, D55) |
| `security.py` | Pure header rules: cross-origin, allowed hosts, HTTPS detection, CSP and security headers (D55) |
| `domain/auth.py` | Single-user login rules: constant-time check, login lock, in-memory sessions (D52) |
| `main.py` | Entry points `pocketslicer` (server) and `pocketslicer-healthcheck` |

Logs contain only counts, outcomes and exception types: never file names or model content. The
engine output of a job is kept in its folder (`engine.log`), not in the app log.
