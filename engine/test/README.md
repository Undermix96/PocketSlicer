# Engine smoke test

Checks that an engine image works as the prototypes assume (P1, R9). It builds a small image
`FROM` the engine image (D5) with invented fixtures ([`fixtures/`](fixtures/)) and runs
[`smoke-test.sh`](smoke-test.sh) inside it. The same commands work on the test VM, on the Debian
server and later in CI.

## Checks

| # | Check |
| --- | --- |
| 1 | `--help` exits 0 and reports version 2.9.7 |
| 2 | All shared libraries resolve (`ldd`) |
| 3 | One STL + invented printer profile → plain-text G-code |
| 4 | Two STLs → one G-code with two labelled objects at different centres. Measures three variants (no option, `--merge`, `--merge --no-dont-arrange`); passes if a `--merge` variant works |
| 5 | `--export-3mf` of one STL, then slicing that 3MF |
| 6 | Two `--load` files: the later one wins (`layer_height = 0.3`) |
| 7 | A CLI option (`--layer-height 0.15`) overrides the profile |
| 8 | G-code has estimated time and filament used (`[mm]` and `[g]`) comments |
| 9 | A malformed STL fails cleanly: exit code 1–123 (124 and 125 mean a timeout), an error message, no G-code |
| 10 | The run is hardened: non-root, root mounted `ro`, empty capability bounding set, no-new-privileges, only `lo` |

The `FINDINGS` section of the output (exit codes, timings, `ldd`, exact statistics lines, error
text) is copied into `docs/ENGINE.md`.

## Run on the test VM (PowerShell, from the repo root)

1. Build the smoke image on top of the loaded engine image:

   ```powershell
   docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer-engine-smoke:2.9.7-test engine/test
   ```

2. Run it hardened:

   ```powershell
   docker run --rm --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --network none pocketslicer-engine-smoke:2.9.7-test
   ```

The run ends with `== RESULT: 10 passed, 0 failed` and exit code 0 when everything works.
