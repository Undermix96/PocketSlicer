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

## Deps downloads from GitHub runners (measured 2026-11-30)

- First release run (46410793866): on the arm64 runner, `https://gmplib.org/download/gmp/gmp-6.2.1.tar.bz2`
  failed on every CMake retry for about 15 minutes. The same URL worked from the owner's Debian
  server on 2026-11-29. Cause not verified (possibly the host refusing data-centre addresses).
- Mirrors checked on 2026-11-30, SHA-256 identical to the hashes pinned in PrusaSlicer 2.9.7
  `deps/+<pkg>/<pkg>.cmake`:
  - `https://ftp.gnu.org/gnu/gmp/gmp-6.2.1.tar.bz2` → `eae9326b…a36b4d7c`
  - `https://ftp.gnu.org/gnu/mpfr/mpfr-4.2.1.tar.bz2` → `b9df9363…e2666aa0`
  - `https://github.com/nigels-com/glew/releases/download/glew-2.2.0/glew-2.2.0.zip` → `a9046a91…be14e0d4`
- With these files in the download folder and the upstream hosts blocked (`--add-host gmplib.org:127.0.0.1`
  and the same for `www.mpfr.org`, `sourceforge.net`), CMake reports "File already exists and hash
  match (skip download)" for all three (measured on the test VM).
