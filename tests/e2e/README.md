# End-to-end tests

Runs the real app image (with the real engine) hardened next to a fake Moonraker, then checks the
whole flow and takes UI screenshots. All data is invented (`engine/test/fixtures/`). Run on the test
VM from the repo root, after loading the engine image (D5, D6: no PrusaSlicer compilation here).

| File | Contents |
| --- | --- |
| `compose.e2e.yaml` | `pocketslicer` (with printer), `app-noprinter` (no `MOONRAKER_URL`, a bad value), `moonraker` (fake), `screens` (Playwright, profile `screens`). Ports on 127.0.0.1 only |
| `fake_moonraker.py` | Fake Moonraker upload endpoint, checks the API key and checksum, records uploads |
| `run_e2e.py` | The checks, PASS/FAIL each, exit 1 on any failure. Includes the P4 checks (presets from the invented bundle, the eight overrides in the G-code, refused values, no secret in responses) and the P5 checks: plate centres equal G-code centres (D27), preview layers equal `;LAYER_CHANGE` (D28), new settings re-arrange without a new upload, a part too large is refused before slicing |
| `screenshots.py` | 390 and 1440 px, English and Italian: start, a refused setting, the plate, and the layer viewer after a settings change and a slice → `out/` (gitignored). Also checks that both viewers draw (software WebGL), that the page has no errors, and that the page's preview decoder reads the same data as `tests/preview_codec.py` |

Commands (Git Bash or PowerShell):

1. `docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer:dev .`
2. `docker compose -f tests/e2e/compose.e2e.yaml up -d --wait`
3. `uv run python tests/e2e/run_e2e.py`
4. `docker compose -f tests/e2e/compose.e2e.yaml --profile screens run --rm screens`
5. `docker compose -f tests/e2e/compose.e2e.yaml down -v`

Retention is checked by unit tests with a fake clock (`tests/test_api.py`), not here: the shortest
setting is one hour.
