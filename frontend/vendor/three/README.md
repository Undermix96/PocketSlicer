# three.js (vendored)

Unmodified files of [three.js](https://threejs.org) **r187** (npm `three` 0.187.0, MIT, see
`LICENSE`), used by the plate and G-code viewers (D29). Checked on 2026-12-01: the tarball's
SHA-512 matched the npm registry `integrity` value (research log `docs/research/2026-12-01-p5-viewers.md`).

| File | From the npm tarball |
| --- | --- |
| `three.module.js`, `three.core.js` | `build/` |
| `addons/controls/OrbitControls.js` | `examples/jsm/controls/` |
| `LICENSE` | package root |
| `SHA256SUMS` | written here; `tests/test_vendor.py` checks every file against it |

The page loads them through the import map in `frontend/index.html` (`three`, `three/addons/`),
the same specifiers a bundler uses. Never edit these files.

Dependabot does not see them (R16). To update:

1. Read the new version and `integrity` from `https://registry.npmjs.org/three/latest`.
2. Download the tarball into an empty folder and check its SHA-512 against `integrity`.
3. Copy the files listed above over these ones, then rewrite `SHA256SUMS`
   (`sha256sum three.module.js three.core.js LICENSE addons/controls/OrbitControls.js`).
4. Update the version and date here, run the tests and the e2e screenshots.
