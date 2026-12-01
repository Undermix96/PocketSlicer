# frontend

Prototype UI (P2, presets and settings since P4, viewers since P5): plain HTML, CSS and JavaScript, no build step, served by the backend at `/`.
It talks only to the REST API (D2) and can be replaced. The polished UI comes in P6.

| File | Contents |
| --- | --- |
| `index.html` | Page structure; every text is a `data-i18n` key |
| `app.js` | API calls, preset choice and setting fields, the two-step job (show the plate, then slice; settings changed after the upload arrange the plate again, D27), job polling, sending to the printer, locale-aware number formatting |
| `viewer/` | P5 viewers, ES modules loaded on demand: `formats.js` (decoders of the binary plate mesh and G-code preview, D28), `preview-worker.js` (decoding off the main thread), `scene.js` (three.js setup, renders on demand, colours from CSS tokens), `plate.js`, `gcode.js` (lines below, ribbons for the selected layer and the two below it), `ui.js` (fetching, slider, legend, WebGL fallback) |
| `vendor/three/` | three.js r187, vendored unchanged with checksums (D29); see its README for updates |
| `params.json` | The settings the page offers (P4: the HANDOFF list), with input type, enum options and limits mirroring the generated schema. The backend accepts any preset key (D23) and validates it (D24); adding a parameter here needs no backend change |
| `styles.css` | Design tokens (CSS variables) for light and dark themes, including the viewer and feature-type colours; 44 px targets |
| `i18n/en.json`, `i18n/it.json` | All visible text (D18). The language follows the browser; English is the default |

Every error and warning code the backend returns must have an `error_<code>` or `warning_<code>`
key in every language, and every parameter in `params.json` a `param_<key>` label (and
`<key>_<value>` for options) that exists in the schema: `tests/test_i18n.py` checks it.

Every text the viewers show is a key too (`tests/test_i18n.py` also reads `viewer/*.js` and
`data-i18n-label`), and every feature type in `viewer/gcode.js` has a `type_<slug>` label and a
`--viewer-type-<slug>` colour.
