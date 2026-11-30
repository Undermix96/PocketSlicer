# frontend

Prototype UI (P2, presets and settings since P4): plain HTML, CSS and JavaScript, no build step, served by the backend at `/`.
It talks only to the REST API (D2) and can be replaced. The polished UI comes in P6.

| File | Contents |
| --- | --- |
| `index.html` | Page structure; every text is a `data-i18n` key |
| `app.js` | API calls, preset choice and setting fields, job polling, sending to the printer, locale-aware number formatting |
| `params.json` | The settings the page offers (P4: the HANDOFF list), with input type, enum options and limits mirroring the generated schema. The backend accepts any preset key (D23) and validates it (D24); adding a parameter here needs no backend change |
| `styles.css` | Design tokens (CSS variables) for light and dark themes, 44 px targets |
| `i18n/en.json`, `i18n/it.json` | All visible text (D18). The language follows the browser; English is the default |

Every error and warning code the backend returns must have an `error_<code>` or `warning_<code>`
key in every language, and every parameter in `params.json` a `param_<key>` label (and
`<key>_<value>` for options) that exists in the schema: `tests/test_i18n.py` checks it.
