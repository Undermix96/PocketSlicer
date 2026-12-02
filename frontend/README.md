# frontend

The web app (P6, D43): TypeScript, Preact, Vite. It talks only to the REST API (D2) and can be
replaced. The Docker image builds it in a Node stage and serves the static result; Node is not in
the final image. Design: [`docs/design/`](../docs/design/README.md) (D34–D41).

| Path             | Contents                                                                                                                                                                                                 |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/core/`      | Logic without a screen: API client, two-step job and resume (D27, D48), editor of the changes, dependency rules (brief §3, D41, D47), value forms and checks, formatting. Tested with Vitest             |
| `src/ui/`        | Preact components, the store, and `tokens.css` (the design tokens, D37: every colour lives there)                                                                                                        |
| `src/viewer/`    | 3D plate and layer viewers (P5, D28): decoders (`formats.ts`, also run by Node in `tests/test_verify11_viewers.py`), preview worker, three.js setup. three.js is loaded on demand                        |
| `src/i18n/`      | All visible text (D18): `en.json`, `it.json`, and `index.ts`. The language follows the browser; English is the default and always bundled, Italian is a chunk fetched on demand. Numbers use a dot (D50) |
| `src/generated/` | Settings catalogue and setting names (D46). Generated, never edited by hand: `src/pocketslicer/tools/settings_catalog_gen.py`                                                                            |
| `public/`        | Manifest, icons, service worker (D45), font licences. The service worker registers only in a secure context (HTTPS); over plain HTTP the app is a normal web page. It never caches `/api/`               |

Every URL is relative, so a reverse proxy with a subpath works. Fonts (Inter, JetBrains Mono, OFL-1.1)
come from npm packages and ship with the build, with their licences (`public/licenses/` and
`third-party-licenses.md` in the build).

Commands (from this folder, Node 26):

```powershell
npm ci
```

```powershell
npm run lint
```

```powershell
npm run typecheck
```

```powershell
npm test
```

```powershell
npm run build
```

`npm run dev` serves the app with `/api` proxied to `http://127.0.0.1:8080`. The browser tests are in
`tests/e2e/` (`ui_flows.py`).

Every error and warning code the backend returns needs an `error_<code>` or `warning_<code>` text in
both languages: `tests/test_i18n.py` and `src/i18n/i18n.test.ts` check it.
