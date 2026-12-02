# UI guidelines

Appearance, layout and behaviour of the web UI, approved by the owner on 2026-12-01 (D37–D41).
Which settings exist and how they depend on each other is in
[`claude-design-brief.md`](claude-design-brief.md). Screens are in [`mockups/`](mockups/README.md).

## 1. Direction

- Dark graphite, **one accent colour** (amber). The accent marks selection, the main action, changed
  values and focus. No second accent.
- Never pure black (`#000000`) as a background.
- Desktop looks like a traditional slicer, in a modern style. Mobile is thumb-first.
- No emoji icons, no gradients, no glass effects.

## 2. Design tokens

All values come from tokens; no scattered hex values.

| Token | Value | Use |
| --- | --- | --- |
| `bg` | `#0E0F11` | Page background, floating toolbars |
| `surface-1` | `#16181B` | Panels, sheet, cards |
| `surface-2` | `#1E2024` | Controls, tiles, rows |
| `surface-3` | `#26292E` | Selected segment, progress track |
| `line` | `#2E3136` | Decorative dividers only |
| `control` | `#6A6E76` | Borders of inputs, selects and outline buttons |
| `text` | `#EDEDEF` | Text |
| `muted` | `#A0A3AA` | Secondary text |
| `disabled-text` | `#8A8D94` | Greyed-out fields |
| `disabled-line` | `#3A3D45` | Border of greyed-out controls |
| `accent` | `#FFC53D` | Selection, main action, changed values |
| `on-accent` | `#0E0F11` | Text on the accent |
| `error` | `#FF5C6C` | Errors, always with icon and text |
| `ok` | `#7FD18B` | Success, always with icon or text |
| `view` | `#131518` | 3D view background |
| `plate-top` | `#1B1D21` | Plate seen from above (mobile) |
| `plate`, `plate-line` | `#23262B`, `#30333A` | Build plate and its grid |
| `object`, `object-line`, `object-top` | `#2B2E34`, `#4E525B`, `#3A3E46` | Models; the selected one is outlined with the accent |

Contrast, computed from the values on 2026-12-01 (WCAG), on `bg`, `surface-1` and `surface-2`:
`text` 13.95–16.40; `muted` 6.46–7.59; `accent` 10.34–12.15 (also under `on-accent`); `error`
5.44–6.39; `control` 3.19–3.75. On `surface-3`: `text` 12.48, `muted` 5.78, `accent` 9.25, `error`
4.86, but `control` only 2.85 (2.97 on `plate`): do not rely on a `control` border there. `line` is
at most 1.36, so it must not be the only boundary of a control.

Scrims, shadows, the link hover and the preview highlights in the mockups have no token yet: give
them one when building.

Amber and red can be confused with a warning or an error by colour alone: warnings and errors always
carry an icon and a text.

**Type:** Inter for the UI, JetBrains Mono for setting keys and layer numbers. Both must be vendored
with their licence files (no Google Fonts at runtime); check the licences when adding them. The static
mockups link no fonts, the screenshots were taken with them loaded.

**Shape:** panels radius 16 px (3D view 20), tiles 12, inputs 9–10, mobile sheet 24 at the top, mobile
main buttons fully rounded. Gaps 8–14 px.

## 3. Layout

### Desktop (1440 px reference)

| Screen | Left | Centre | Right |
| --- | --- | --- | --- |
| Main | Presets, objects | 3D plate | Quick setting tiles, details of the open tile, Slice |
| Preview | Presets, objects, legend | Layer view, layer and move sliders | Estimate, changes, send buttons |
| Settings (full page, D39) | Print / Filament / Printer, then pages | Groups of settings, search, "Only changed" | Changes of this slice, Slice |

### Mobile (390 px reference)

- Main: plate on top, bottom sheet. The sheet has three tabs, **Presets / Quick settings / Objects**
  (D40). The round 7 screens show only the quick settings and omit the tabs; the state screens
  (29) shows the look of the tabs, with older labels (Profile / Tune / Objects) and 40 px height: use
  the D40 labels and at least 44 px.
- Settings: full page with back button, Simple/Advanced toggle, Print / Filament / Printer, search,
  page chips, list, bottom bar with the change count and Slice.
- Dialogs and errors are bottom sheets.

## 4. Behaviour

- **Quick settings** are the main interface: six tiles (brief §2). Tapping a tile opens its main
  control and sub-settings; one tile open at a time. A changed tile has an accent border and a dot.
- The tile values follow the mockups: `0.20 mm`, `18%`, perimeter count, `On`/`Off`,
  brim as type and width, temperatures as `nozzle/bed` of the other layers.
- **Settings screen** has a Simple / Advanced toggle. The Printer tab is separate and carries a fixed
  warning (D39).
- A field whose condition is false is **greyed out, not hidden**, and says why under its label
  ("Needs supports or a raft"). The rules are exactly those of the brief, including the fields that
  stay editable with supports off (D41).
- A changed field has an accent label and border, the word "Changed" and the preset value. Changes
  apply to the current slice only. "Reset to presets" clears them. The mobile mockups and the popups
  omit the preset value, and no mobile screen has "Reset to presets": build both on mobile too. The
  change count in the mobile settings bottom bar is the "Only changed" filter.
- Existing behaviour that the mockups do not draw must be kept unless the owner decides otherwise:
  the confirmation before a print starts, the two-step job (upload, the server arranges the plate,
  then slice; a changed setting arranges again, D27), engine refusals shown with the engine's reason
  (D26), configuration warnings, the LAN/VPN notice (D10), the source link and version, and the
  fallback without WebGL.
- Login and blocked screens (P7, D52, D53) have no mockup: one centred card on the
  page background built from the existing tokens (D37), with the plain-HTTP warning as a `warn`
  card. Reviewed with the owner on the release build. The log-out link sits in the notices footer.
- Settings forced by another setting use a confirmation with the list of changes (brief §3). The
  mockups show spiral vase, bridging perimeters and 100 % infill; the other rows of the brief's table
  need the same dialog.
- Turning supports on also turns automatic supports on, and says so (D36).
- Choices are real drop-down lists with readable labels in English and Italian, never raw keys
  (D40). In the mockups they show keys and cycle on tap: do not copy that. Italian names are in the
  parameters CSV.
- Settings the chosen presets do not contain cannot be changed (brief §3). The mockups do not draw
  this case.

## 5. Accessibility

WCAG AA. Status never by colour alone. Full keyboard use, visible focus, `prefers-reduced-motion`.
Touch targets at least 44 px on mobile. `color-scheme: dark` so native controls are dark.

## 6. Where the mockups are not the truth

Check each against the REST API and the code before building it. A control in a mockup is not a
decision to add the feature behind it.

- The current API has no way to cancel a slice (30), to add, remove or copy models in an existing job
  ("+ Add", copy counts), or to read the printer's status ("klipper.lan · idle").
- A failed job returns a code and a free-text reason, not the offending field: screen 28's values and
  "Edit first layer height" are illustrative.
- The prototype script in `mockups/src/r7-app.dc.html` is not a rule source; implement from the brief.
  Known gaps: minimum shell thickness ignores `ensure_vertical_shell_thickness`; the 100 % dialog
  reacts only to the density, not to a pattern change; the spiral vase dialog reacts only to switching
  spiral vase on, and "Yes" does not set `thin_walls`; the raft contact reason is wrong when the cause
  is a contact distance of 0; reasons and change lists show raw keys (D40).
- The override "Set / Not set" button is 36 px on mobile: make it 44 px.

- All names, values, times, weights and hosts are invented sample data.
- Slicing progress steps, percentage and time left (screen 30), the last-attempt time (31) and the
  preview's statistics (09) are illustrations; the backend may not provide them.
- The state screens (29–31) and the preview (09) predate the settings redesign: keep their state
  content, take headers, tiles, wording ("Advanced" link, "Process") and counts from screens 01–28.
- The preview mockup is a single-accent sketch. The real viewers (P5, `frontend/src/viewer/`) colour
  G-code by feature type; those data colours are not a second UI accent.
- The plate drawing is a placeholder for the real three.js plate viewer.
- The mockups draw every Simple setting and two Advanced pages (Infill, Support material). The other
  Advanced pages follow the same layout, from the brief.

## 7. Points settled for P6 (2026-12-01)

- "Slice & print" in one tap is drawn but not built (D49).
- The frontend uses a build step: Vite, TypeScript, Preact (D43).
- Dark theme only (D44). The plum theme ([`mockups/theme-plum/`](mockups/theme-plum/)) is kept as a
  possible alternative, not to be built now (D37).
- Setting metadata is generated, rules are hand-written (D46). Invalid values are shown, not
  corrected; the brief's confirmations apply to every change, spiral vase included (D47).
- The current job is resumed after a reload (D48). Other drawn controls that are not built: D49.
- Not drawn, so designed during the build from the tokens: mobile preview and send screens, adding
  models on mobile, preparing / arranging / ready states and arrangement errors, empty states,
  success after sending. With several extruders only the first value is edited (R14).
- Desktop layout from 1024 px wide, mobile layout below it.
