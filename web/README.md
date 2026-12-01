# web

The P6 web app (D43): TypeScript, Preact, Vite. It talks only to the REST API (D2) and can be
replaced. While it is being built, `../frontend/` is still the page the app serves; the image holds
both (`/app/web` is served with `FRONTEND_DIR=/app/web`).

| Path             | Contents                                                                                                                                                                                     |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/core/`      | Logic without a screen: API client, two-step job and resume (D27, D48), editor of the changes, dependency rules (brief §3, D41, D47), value forms and checks, formatting. Tested with Vitest |
| `src/generated/` | Settings catalogue and labels (D46). Generated, never edited by hand: see `src/pocketslicer/tools/settings_catalog_gen.py`                                                                   |
| `src/viewer/`    | 3D plate and layer viewers (P5, D28): decoders, preview worker, three.js setup                                                                                                               |
| `src/ui/`        | Preact components and design tokens (D37)                                                                                                                                                    |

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
