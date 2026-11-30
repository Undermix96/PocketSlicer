# pocketslicer (backend)

FastAPI backend of PocketSlicer: REST API, background slicing, sending to Moonraker.
Decisions: D12 (engine as a CLI subprocess), D16 (configuration from the environment),
D17 (Python 3.15 via uv), D18 (stable error codes, UI translations). Engine facts: `docs/ENGINE.md`.

| Module | Contents |
| --- | --- |
| `domain/` | Pure rules, no I/O: job states and error codes, CLI arguments and result classification (R11), G-code statistics, safe file names |
| `ports.py` | Interfaces: `SlicerEngine`, `PrinterHost` |
| `adapters/prusaslicer_cli.py` | PrusaSlicer 2.9.7 console binary as a subprocess |
| `adapters/moonraker.py` | Moonraker file upload (`/server/files/upload`) |
| `config.py` | Environment variables → `Settings` with warning codes, never a crash |
| `store.py` | Jobs in memory, files under `<DATA_DIR>/jobs/<id>/`, retention cleanup |
| `worker.py` | One slice at a time, in order; bounded by `MAX_QUEUED_JOBS` |
| `api.py` | REST API (`/api/...`), JSON errors `{"error": code}`, static frontend |
| `main.py` | Entry points `pocketslicer` (server) and `pocketslicer-healthcheck` |

Logs contain only counts, outcomes and exception types: never file names or model content. The
engine output of a job is kept in its folder (`engine.log`), not in the app log.
