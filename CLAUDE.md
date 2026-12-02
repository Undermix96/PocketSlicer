# CLAUDE.md — PocketSlicer

Self-hosted, mobile-first web slicer that drives the PrusaSlicer engine (2.9.7 console/CLI build) in Docker and sends G-code to Klipper via Moonraker.

## Where information lives

| What | Where | Read | Update |
| --- | --- | --- | --- |
| Work state: roadmap (phases P0–P6, tasks), next step, diary, status, what to test, open questions, incidents | Heph project `pocketslicer` | At session start (heph plugin briefing) | As work progresses. Never in repo files |
| Durable decisions (the "why"), `D<n>` | [`DECISIONS.md`](DECISIONS.md) | Before changing a component | With each decision, in the same commit |
| Original handoff: goal, rejected alternatives, prototype plan, draft API (Italian, kept as is) | [`docs/HANDOFF.md`](docs/HANDOFF.md) | Before planning a phase | Never edited. Changes go to `DECISIONS.md` |
| Original technical notes: build, CLI, Moonraker, 3.0 changes (Italian, kept as is) | [`docs/TECH_NOTES.md`](docs/TECH_NOTES.md) | Before engine, CLI or Moonraker work | Never edited. Measured results go to `docs/ENGINE.md` |
| Research log: facts checked, their sources and dates | [`docs/research/`](docs/research/) (one file per session, `YYYY-MM-DD-<topic>.md`) | Before looking something up again | When you verify an external fact |
| Risk register | [`docs/RISKS.md`](docs/RISKS.md) | Before planning a phase | When a risk appears, changes or is closed |
| UI design: guidelines, mockups, settings brief, parameter reference | [`docs/design/`](docs/design/README.md) | Before any frontend work | When the design changes (with its decision) |
| Engine build and measured CLI behaviour | [`docs/ENGINE.md`](docs/ENGINE.md) | Before touching `engine/` or the CLI adapter | With each engine change or measurement |

Precedence: `DECISIONS.md` > `docs/HANDOFF.md` > `docs/TECH_NOTES.md`. Verified facts in `docs/research/` and `docs/ENGINE.md` override `[da verificare]` claims in TECH_NOTES.

## Non-negotiable rules

- PrusaSlicer is called only as a separate process through its CLI. Never link `libslic3r` or vendor PrusaSlicer code without a new decision (D12).
- Never put "Prusa" in the project name, logo or branding. Mention it descriptively only (D11).
- License is AGPL-3.0-or-later (D4). Every image ships the AGPL text. Releases attach the PrusaSlicer + deps source tarball and no binaries (D8).
- PrusaSlicer stays pinned to `version_2.9.7` until the owner decides an upgrade (D3).
- Engine test builds are run by the owner on the Debian server. Claude never compiles PrusaSlicer on the test VM: build `app` test images `FROM` the loaded engine image (D5, D6).
- Public images come only from the manually triggered GitHub Actions workflow (D7), for amd64 + arm64 (D9), tagged `YYYY.MM.DD-b<n>` with a global, never-resetting build counter (D13).
- Single-user login from the environment (D52), but no security audit yet (D54): LAN/VPN only. Do not present the app as safe to expose.
- Independent verifications (owner's global rule) run in a fresh sub-agent with model Sonnet 5.5 and medium effort; tell it the D32 threat model.
- Threat model until publication (D32): fix bugs a good-faith LAN user can hit; record security issues that need online exposure or a malicious actor in the gitignored `private/security-backlog.md`, never in the repo, and fix them before publication.
- Example profiles and models are invented and marked as such. The owner's real profiles go in the gitignored `private/` folder.

## Commands

- One-time per clone: `pre-commit install` (gitleaks on staged changes, needs Docker; D14).
- Python checks, as CI runs them: `uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy`, `uv run pytest -q`.
- Web app (`frontend/`, Node 26), as CI runs it: `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`. Settings catalogue and labels (generated, D46): `uv run python -m pocketslicer.tools.settings_catalog_gen PrintConfig.cpp PrusaSlicer_it.po` (sources fetched as the generator's docstring says).
- Lint, exactly as CI runs it (from the main checkout, not a worktree): `bash scripts/lint.sh`. From PowerShell use Git Bash, not WSL: `& "C:\Program Files\Git\bin\bash.exe" scripts/lint.sh`.
- Engine build (owner, Debian server) and transfer to the test VM: [`engine/README.md`](engine/README.md).
- Engine smoke test on the test VM (PowerShell from the repo root, after `docker load`), in [`engine/test/README.md`](engine/test/README.md):
  `docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer-engine-smoke:2.9.7-test engine/test`, then
  `docker run --rm --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --network none pocketslicer-engine-smoke:2.9.7-test`.
- App image on the test VM (from the repo root, after `docker load` of the engine): `docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer:dev .`; tests inside it: `--target test`, see [`tests/e2e/README.md`](tests/e2e/README.md) for the end-to-end stack and screenshots.
- Release (manual only, D7): `gh workflow run release.yml --ref main`, then check the run and the GitHub Release. The engine is rebuilt only when `engine/Dockerfile` or `engine/build-step.sh` change (D20).
