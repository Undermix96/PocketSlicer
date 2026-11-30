# Research log — 2026-11-30 (release asset limits)

Facts checked on 2026-11-30. Decisions: [`../../DECISIONS.md`](../../DECISIONS.md). Earlier:
[`2026-11-29-p1-engine.md`](2026-11-29-p1-engine.md).

## GitHub Release asset limits (verified 2026-11-30)

Source: GitHub Docs, "About releases"
(https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases), read through
the docs article API on 2026-11-30.

- Up to 1000 assets per release.
- Each file must be under **2 GiB**.
- No limit on the total size of a release, and no bandwidth limit.

Consequence: the engine sources tarball (452,540,009 bytes, measured 2026-11-30, `docs/ENGINE.md`)
fits as a single asset (R10).
