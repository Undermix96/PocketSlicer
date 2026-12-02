# End-to-end tests

Runs the real app image (with the real engine) hardened next to a fake Moonraker, then checks the
whole flow and takes UI screenshots. All data is invented (`engine/test/fixtures/`). Run on the test
VM from the repo root, after loading the engine image (D5, D6: no PrusaSlicer compilation here).

| File | Contents |
| --- | --- |
| `compose.e2e.yaml` | `pocketslicer` (with printer), `app-noprinter` (no `MOONRAKER_URL`, a bad value, the password from a `*_FILE` secret), `app-noauth` (no credentials: blocked), `moonraker` (fake), `ui` (Playwright, profile `ui`). Ports on 127.0.0.1 only. Invented credentials in the compose file and `invented-password.txt` (D52) |
| `fake_moonraker.py` | Fake Moonraker upload endpoint, checks the API key and checksum, records uploads |
| `run_e2e.py` | The checks, PASS/FAIL each, exit 1 on any failure. Includes the P4 checks (presets from the invented bundle, the eight overrides in the G-code, refused values, no secret in responses) and the P5 checks: plate centres equal G-code centres (D27), preview layers equal `;LAYER_CHANGE` (D28), new settings re-arrange without a new upload, a part too large is refused before slicing |
| `ui_flows.py` | The web app in a real browser (390, 1440, 360 and 1024 px, English and Italian): upload, quick settings, the settings screen with a confirmation, an invalid value, a greyed field and search, slicing, the layer viewer, sending with its confirmation, resume after a reload, an engine refusal, no WebGL, keyboard only, no printer, the service worker, login over HTTP with its warning and a wrong password, the blocked page, a session that ends mid-work (the login opens over the app, the refused slice is sent again), log out. Any Content Security Policy violation in the console fails a run (D55). Every screen is checked with axe-core, for sideways scroll and (phone) 44 px targets. Screenshots → `out/` (gitignored) |

`run_e2e.py` reads the compose services by the default project name: do not pass `-p` to the compose commands below.

Commands (Git Bash or PowerShell):

1. `docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer:dev .`
2. `docker compose -f tests/e2e/compose.e2e.yaml up -d --wait`
3. `uv run python tests/e2e/run_e2e.py`
4. `npm ci` in `frontend/` (axe-core), then `docker compose -f tests/e2e/compose.e2e.yaml --profile ui run --rm ui`
5. `docker compose -f tests/e2e/compose.e2e.yaml down -v`

Retention is checked by unit tests with a fake clock (`tests/test_api.py`), not here: the shortest
setting is one hour.
