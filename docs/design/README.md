# UI design

What is in this folder and which file to read. Decisions are in [`DECISIONS.md`](../../DECISIONS.md)
(D34–D41) and win over everything here. Work state lives in Heph, not here.

| File | Contents | Read it for |
| --- | --- | --- |
| [`ui-guidelines.md`](ui-guidelines.md) | Design tokens, layout, screens, behaviour, accessibility, open points | Building the UI |
| [`mockups/`](mockups/README.md) | Screenshots, static HTML and sources of every approved screen | The visual reference |
| [`claude-design-brief.md`](claude-design-brief.md) | Which settings the UI has, quick settings, modes, dependencies and confirmations | Settings content and rules |
| [`prusaslicer-parameters.md`](prusaslicer-parameters.md), [`.csv`](prusaslicer-parameters.csv) | Reference of all parameters; the CSV also has the Italian names and the tooltips | Labels, types, ranges |
| [`prusaslicer-dependencies.md`](prusaslicer-dependencies.md) | How settings depend on each other | Rules the brief condenses |

Order of precedence: `DECISIONS.md`, then the brief for settings and rules, then
`ui-guidelines.md` for appearance and layout, then the mockups.

The exploration that led here (rounds 1–7) is on a private Claude Design canvas of the owner. It is
history, not a source of truth.
