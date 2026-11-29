# engine — PrusaSlicer console image

This folder builds the **engine image**: the PrusaSlicer `version_2.9.7` console (CLI) binary, built
statically from source, with its `resources/` and license texts (D3, D5). The app image starts
`FROM` it. PocketSlicer calls the binary only as a separate process (D12).

What lives where:
- Build recipe: [`Dockerfile`](Dockerfile). Smoke test: [`test/`](test/).
- Measured build and CLI behaviour: [`../docs/ENGINE.md`](../docs/ENGINE.md) (written in P1).
- Facts behind the build flags: [`../docs/research/2026-11-29-p1-engine.md`](../docs/research/2026-11-29-p1-engine.md).
- Decisions: D3 (version, flags), D5 (two images), D6 (test builds on the Debian server), D8 (release contents), D15 (no STEP).

## Targets

| Target | Output |
| --- | --- |
| `runtime` (default) | Engine image. Binary at `/opt/prusaslicer/bin/prusa-slicer` (also on `PATH`), resources at `/opt/prusaslicer/resources`, licenses under `/usr/share/licenses/`. Runs as uid/gid `10001` |
| `source` | `pocketslicer-engine-sources-version_2.9.7.tar.gz` + `SHA256SUMS`. One top-level folder: upstream PrusaSlicer at the pinned commit (prebuilt binaries removed and listed), every deps source archive the build downloaded, the build recipe (`build-recipe/`) and `MANIFEST.txt` (`sha256sum -c MANIFEST.txt` inside the folder checks the archives). No binaries (D8) |

Other stages (`base`, `fetch`, `deps`, `slicer`) are build steps. `deps` is the slow, cached layer.

Excluded from the deps bundle: wxWidgets, OpenCSG (GUI only), Catch2 (tests), OCCT (STEP import, D15).

## Build a test image on the Debian server (owner, D6)

Run these on the Debian 13 server, in a clone of this repo, in bash. Each command is one step.

0. Check that BuildKit with buildx is available (the `source` export needs it), and make pipelines
   report a failed build instead of the exit status of `tee`:

   ```bash
   docker buildx version
   ```

   ```bash
   set -o pipefail
   ```

1. Note the RAM used before the build (baseline, MB):

   ```bash
   free -m | awk '/^Mem:/ {print $3}'
   ```

2. In a second terminal, in the same folder (step 5 reads `mem.log` from there), sample used RAM
   every 30 s while the build runs (stop it with Ctrl+C after the build):

   ```bash
   while sleep 30; do echo "$(date +%T) $(free -m | awk '/^Mem:/ {print $3}')"; done | tee mem.log
   ```

3. Build the engine image (`JOBS=3` is the starting value; wall time is printed at the end). The
   deps are built in about ten cached groups, so a failure keeps the groups built before it:

   ```bash
   time docker build --progress=plain --build-arg JOBS=3 --target runtime -t pocketslicer-engine:2.9.7-test engine/ 2>&1 | tee build.log
   ```

4. Build the sources tarball. It reuses the cached deps layer only if `JOBS` is the same as in step 3:

   ```bash
   docker build --progress=plain --build-arg JOBS=3 --target source --output type=local,dest=engine-sources engine/ 2>&1 | tee source.log
   ```

5. Collect the numbers for `docs/ENGINE.md`:

   ```bash
   docker image ls pocketslicer-engine:2.9.7-test
   ```

   ```bash
   ls -l engine-sources/
   ```

   ```bash
   (cd engine-sources && sha256sum -c SHA256SUMS)
   ```

   ```bash
   sort -k2 -n mem.log | tail -n 1
   ```

   ```bash
   docker system df
   ```

   Peak build RAM is estimated as the highest value in `mem.log` minus the baseline of step 1 (other
   VMs and containers on the server also move this number).

6. Save the image for the transfer:

   ```bash
   docker save pocketslicer-engine:2.9.7-test | gzip > pocketslicer-engine-2.9.7-test.tar.gz
   ```

   ```bash
   sha256sum pocketslicer-engine-2.9.7-test.tar.gz
   ```

7. Copy `pocketslicer-engine-2.9.7-test.tar.gz` to the Windows test VM (method TBD by the owner).

### If the build fails

- Send the last 300 lines: `tail -n 300 build.log`. When a long step fails it prints the lines that
  look like errors and the last 150 lines of its log, because BuildKit clips fast output. The full
  log of a failed step is not kept (BuildKit discards that layer).
- Out of memory (a compiler killed, `Killed signal terminated program cc1plus`): rebuild with
  `--build-arg JOBS=2`. Changing `JOBS` rebuilds every dependency.
- Do not prune the build cache between attempts: a fix in a later step then reuses every deps
  group and stage built before it.
- Disk usage of images and cache: `docker system df`.

## Load the image on the test VM (PowerShell)

```powershell
docker load -i pocketslicer-engine-2.9.7-test.tar.gz
```

```powershell
docker run --rm pocketslicer-engine:2.9.7-test
```

The second command prints the PrusaSlicer help. The smoke test is described in [`test/`](test/).

## Using the image

- The binary needs a writable data directory. With a read-only root filesystem pass one under a
  writable mount, for example `--datadir /tmp/prusaslicer`.
- Public image names and tags (`YYYY.MM.DD-b<n>`, D13) come from the release workflow in P3. The
  `2.9.7-test` tag is local only.
