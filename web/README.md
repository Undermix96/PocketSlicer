# web

The P6 web app (D43): TypeScript, Preact, Vite. It talks only to the REST API (D2) and can be
replaced. While it is being built, `../frontend/` is still the page the app serves; the image holds
both (`/app/web` is served with `FRONTEND_DIR=/app/web`).

| Path          | Contents                                                                       |
| ------------- | ------------------------------------------------------------------------------ |
| `src/viewer/` | 3D plate and layer viewers (P5, D28): decoders, preview worker, three.js setup |
| `src/ui/`     | Preact components and design tokens (D37)                                      |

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
