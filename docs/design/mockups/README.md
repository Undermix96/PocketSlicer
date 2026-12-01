# Mockups

The visual reference of the UI. **All data in them is invented sample data.** Where a mockup and the
[guidelines](../ui-guidelines.md) differ, the guidelines win (§6 lists the known differences).

| Folder | Contents |
| --- | --- |
| `screens/` | PNG screenshots at 1440 px (desktop, full height) and 390 × 844 px (mobile) |
| `html/` | The same screens as static HTML, to inspect sizes and styles. No scripts, fonts not linked |
| `src/` | Claude Design sources (`.dc.html`). `r7-app.dc.html` is the interactive component behind screens 01–08 and 20–28; its script has the prototype logic, with known gaps (guidelines §6): do not copy its rules. They need the canvas runtime to run and are reference only |
| `theme-plum/` | Alternative theme kept for later (D37), older settings layout: reference for colours and shapes only |

Made on 2026-12-01 from the canvas sources with a one-off converter (not part of the repo), so do not
edit `screens/` or `html/` by hand.

## Screens

| File prefix | Screen |
| --- | --- |
| 01, 02 | Desktop main: quick settings; supports tile open |
| 03 | Desktop confirmation: spiral vase |
| 04, 07, 08 | Desktop settings, Simple: Print, Filament, Printer |
| 05, 06 | Desktop settings, Advanced: Infill; Support material with supports off |
| 09 | Desktop preview |
| 20–23 | Mobile main: quick settings; supports, temperatures and infill open |
| 24–26 | Mobile settings: Simple; Advanced Infill; supports off |
| 27 | Mobile confirmation: bridging perimeters |
| 28 | Mobile: slicing refused by the engine (D33) |
| 29–31 | Mobile states: not sliced, slicing, upload error |
