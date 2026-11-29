# Risk register

Known risks for PocketSlicer. Each row has its impact, the planned mitigation and the decision it relates to (see [`../DECISIONS.md`](../DECISIONS.md)).
Facts behind them are in [`research/`](research/). Work state lives in Heph.

| # | Risk | Impact | Mitigation | Decision |
|---|---|---|---|---|
| R1 | The PrusaSlicer 2.9.7 console static build fails or needs patches in Docker | The project is blocked (it is the core) | P1 is a feasibility phase done first. Fall back to Trident Studio (OrcaSlicer) only by a new decision | D3 |
| R2 | The engine build runs out of RAM on the shared Debian server | Other VMs and containers there are affected | Start with `JOBS=3`. The owner watches memory and lowers the value if needed | D6 |
| R3 | The 14 GB disk of GitHub runners is too small for deps + slicer | The CI build fails | Free the runner disk first and measure in P3. Cache the deps layer | D7, D9 |
| R4 | The arm64 build fails or exceeds the 6 h job limit | No arm64 image | Native arm runners and a deps cache. If it still fails, decide whether to drop arm64 | D9 |
| R5 | Our reading of the AGPL obligations is wrong | License non-compliance | Release a source tarball (D8). Get a competent check before the first public release | D4, D8 |
| R6 | Prusa trademark concerns | Forced rename | No "Prusa" in name or logo, descriptive mentions only, a non-affiliation note | D11 |
| R7 | The app is exposed without auth | Anyone reachable could slice or print on the printer | LAN/VPN only. Public images from P3 carry a LAN/VPN-only warning. Revisit at P6 | D10 |
| R8 | PrusaSlicer 3.x changes the CLI and profile format (`--load` JSON only) | The upgrade needs profile conversion and adapter changes | Version pinned. The engine sits behind an adapter. Upgrades are decided by the owner | D3, D12 |
| R9 | CLI behaviour on 2.9.7 differs from the notes (multiple `--load`, G-code stats keys) | Prototype assumptions are wrong | Verify with smoke tests in P1 and record the results in `docs/ENGINE.md` | D3 |
| R10 | The source tarball exceeds the GitHub Release asset size limit (believed 2 GB per file, unverified) | Releases cannot carry the source as planned | Measure in P1; split the tarball or host it elsewhere with a new decision | D8 |
