# PocketSlicer engine image: PrusaSlicer console (CLI) build, static, pinned (D3).
#
# Do not break (D12): PocketSlicer calls PrusaSlicer only as a separate process through its CLI.
# This image holds the binary, its resources/ and the license texts; nothing links libslic3r.
#
# Targets (D5, D8):
#   runtime  the engine image (default, last stage). The app image starts FROM it.
#   source   exports the sources tarball for the GitHub Release: upstream PrusaSlicer at the pinned
#            commit, every deps source archive the build downloaded and this build recipe
#            (no binaries, D8).
#
# Build commands, measurements and the transfer to the test VM: engine/README.md.
# Measured behaviour: docs/ENGINE.md. Facts behind the flags: docs/research/2026-11-29-p1-engine.md.

# Base image: Debian 13 slim, pinned by digest on both FROM lines below (keep them equal).
# Literal FROM lines, not an ARG, so Dependabot can update them (D14).

# ---------------------------------------------------------------------------------------------
# base: toolchain. GLU/GL and D-Bus headers are needed even without the GUI: on Linux the 2.9.7
# top-level CMakeLists requires OpenGL, GLEW and DBus1 unconditionally. PNG is "system provided"
# on Linux in the deps bundle, so it comes from Debian (static .a included); ZLIB is checked on the
# system and also built by the bundle. python3 is needed by the z3 build. LANG=C.UTF-8: without a
# UTF-8 locale CMake cannot unpack the Boost archive ("Pathname cannot be converted from UTF-8").
# build-step keeps the full log of each long step and prints its errors on failure.
# ---------------------------------------------------------------------------------------------
FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS base
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV LANG=C.UTF-8
COPY --chmod=0755 build-step.sh /usr/local/bin/build-step
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      autoconf automake build-essential ca-certificates cmake curl file git libdbus-1-dev \
      libglu1-mesa-dev libpng-dev libtool m4 pkg-config python3 texinfo zlib1g-dev \
 && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------------------------
# fetch: shallow clone of the pinned tag; the commit is checked so a moved tag fails the build.
# ---------------------------------------------------------------------------------------------
FROM base AS fetch
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG PRUSASLICER_TAG=version_2.9.7
ARG PRUSASLICER_COMMIT=450d70dd81c9b8990bc6bc8e690e31f82ddceb11
RUN git clone --depth 1 --branch "${PRUSASLICER_TAG}" https://github.com/prusa3d/PrusaSlicer.git /src/PrusaSlicer \
 && actual="$(git -C /src/PrusaSlicer rev-parse HEAD)" \
 && if [ "${actual}" != "${PRUSASLICER_COMMIT}" ]; then \
      echo "Tag ${PRUSASLICER_TAG} points to ${actual}, expected ${PRUSASLICER_COMMIT}" >&2; exit 1; \
    fi

# ---------------------------------------------------------------------------------------------
# deps: Prusa's deps/ bundle, static, console subset (D3, D15).
# Excluded: wxWidgets, OpenCSG (GUI only), Catch2 (tests), OCCT (STEP import, D15).
# Parallelism is capped at JOBS (D6, R2): DEP_MAX_THREADS covers the CMake-based packages; GMP and
# MPFR call a bare `make -j` and OpenSSL uses the CPU count, so their build scripts are patched to
# JOBS. oneTBB 2021.5.0 builds with -Werror by default (TBB_STRICT), which newer GCC breaks, so
# TBB_STRICT is turned off. The patches touch only deps build scripts, never PrusaSlicer code (D12).
# Each group of dependencies is its own RUN, so a failure (or a failed download) keeps every group
# built before it in the cache. Changing JOBS invalidates all of them.
# ---------------------------------------------------------------------------------------------
FROM fetch AS deps
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG JOBS=3
RUN deps=/src/PrusaSlicer/deps \
 && sed -i -E "s/(BUILD_COMMAND +make -j)[[:space:]]*$/\1${JOBS}/" "${deps}/+GMP/GMP.cmake" "${deps}/+MPFR/MPFR.cmake" \
 && sed -i -E "s/^ProcessorCount\(NPROC\)$/set(NPROC ${JOBS})/" "${deps}/+OpenSSL/OpenSSL.cmake" \
 && sed -i -E "s/^([[:space:]]*)-DTBB_TEST=OFF$/&\n\1-DTBB_STRICT=OFF/" "${deps}/+TBB/TBB.cmake" \
 && grep -Eq "make -j${JOBS}$" "${deps}/+GMP/GMP.cmake" \
 && grep -Eq "make -j${JOBS}$" "${deps}/+MPFR/MPFR.cmake" \
 && grep -Fqx "set(NPROC ${JOBS})" "${deps}/+OpenSSL/OpenSSL.cmake" \
 && grep -Eq "^[[:space:]]*-DTBB_STRICT=OFF$" "${deps}/+TBB/TBB.cmake"
RUN cmake -S /src/PrusaSlicer/deps -B /build/deps \
      -DCMAKE_BUILD_TYPE=Release \
      -DDEP_MAX_THREADS="${JOBS}" \
      -DPrusaSlicer_deps_PACKAGE_EXCLUDES="wxWidgets|OpenCSG|Catch2|OCCT" \
      -DPrusaSlicer_deps_DEP_DOWNLOAD_DIR=/build/deps-download \
      -DPrusaSlicer_deps_DEP_INSTALL_PREFIX=/opt/deps
# Some upstream download hosts refuse or stall data-centre clients (gmplib.org timed out for 15 min
# on GitHub runners, 2026-11-30). The same archives come from mirrors here, checked against the
# SHA-256 that Prusa pins in deps/+<pkg>/<pkg>.cmake; CMake then finds a file with the right hash
# in the download folder and skips its own download. Hashes verified identical on 2026-11-30.
RUN set -e; \
    fetch() { \
      mkdir -p "/build/deps-download/$1"; \
      curl -fsSL --retry 5 --retry-delay 10 --max-time 600 -o "/build/deps-download/$1/$2" "$4"; \
      echo "$3  /build/deps-download/$1/$2" | sha256sum -c -; \
    }; \
    fetch GMP gmp-6.2.1.tar.bz2 eae9326beb4158c386e39a356818031bd28f3124cf915f8c5b1dc4c7a36b4d7c \
      https://ftp.gnu.org/gnu/gmp/gmp-6.2.1.tar.bz2; \
    fetch MPFR mpfr-4.2.1.tar.bz2 b9df93635b20e4089c29623b19420c4ac848a1b29df1cfd59f26cab0d2666aa0 \
      https://ftp.gnu.org/gnu/mpfr/mpfr-4.2.1.tar.bz2; \
    fetch GLEW glew-2.2.0.zip a9046a913774395a095edcc0b0ac2d81c3aacca61787b39839b941e9be14e0d4 \
      https://github.com/nigels-com/glew/releases/download/glew-2.2.0/glew-2.2.0.zip
# Dependency order (from the deps Makefile): CGAL needs Boost, GMP, MPFR; OpenVDB needs Blosc,
# Boost, OpenEXR, TBB; CURL needs OpenSSL; LibBGCode needs Boost, heatshrink.
# The consecutive RUNs are deliberate (one cache layer per group); hadolint reports them as DL3059 info.
RUN for t in ZLIB GMP MPFR; do build-step "deps-${t}" cmake --build /build/deps --target "dep_${t}" -j 1 || exit 1; done
RUN build-step deps-Boost cmake --build /build/deps --target dep_Boost -j 1
RUN build-step deps-TBB cmake --build /build/deps --target dep_TBB -j 1
RUN for t in Blosc OpenEXR; do build-step "deps-${t}" cmake --build /build/deps --target "dep_${t}" -j 1 || exit 1; done
RUN build-step deps-OpenVDB cmake --build /build/deps --target dep_OpenVDB -j 1
RUN build-step deps-CGAL cmake --build /build/deps --target dep_CGAL -j 1
RUN for t in OpenSSL CURL; do build-step "deps-${t}" cmake --build /build/deps --target "dep_${t}" -j 1 || exit 1; done
RUN for t in Cereal EXPAT Eigen GLEW JPEG NLopt NanoSVG Qhull heatshrink json LibBGCode; do \
      build-step "deps-${t}" cmake --build /build/deps --target "dep_${t}" -j 1 || exit 1; \
    done
RUN build-step deps-z3 cmake --build /build/deps --target dep_z3 -j 1
# Anything left in the default target (normally nothing).
RUN build-step deps-all cmake --build /build/deps -j 1
# License texts of the statically linked dependencies and of PrusaSlicer's bundled_deps, shipped
# in the runtime image. Best effort: files named LICENSE/COPYING/NOTICE/README.ijg and LICENSES/
# folders, two levels deep. Not a legal review (R5).
RUN mkdir -p /opt/deps-licenses \
 && for dir in /build/deps/dep_*-prefix/src/dep_* /src/PrusaSlicer/bundled_deps/*; do \
      [ -d "${dir}" ] || continue; \
      case "${dir}" in *-stamp|*-build) continue ;; esac; \
      name="$(basename "${dir}")"; name="${name#dep_}"; \
      case "${dir}" in /src/PrusaSlicer/bundled_deps/*) name="bundled_${name}" ;; esac; \
      find "${dir}" -maxdepth 2 -type f \( -iname 'licen[cs]e*' -o -iname 'copying*' \
          -o -iname 'notice*' -o -iname 'readme.ijg' -o -path "${dir}/LICENSES/*" \) -printf '%P\n' \
        | while IFS= read -r rel; do \
            install -D -m 0644 "${dir}/${rel}" "/opt/deps-licenses/${name}/${rel}"; \
          done; \
    done \
 && find /opt/deps-licenses -type f | sort

# ---------------------------------------------------------------------------------------------
# slicer: console build (D3, D15), installed to /opt/prusaslicer (bin/ and resources/ side by
# side: on Linux the binary looks for <canonical binary dir>/../resources).
# ---------------------------------------------------------------------------------------------
FROM deps AS slicer
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG JOBS=3
RUN cmake -S /src/PrusaSlicer -B /build/slicer \
      -DCMAKE_BUILD_TYPE=Release \
      -DSLIC3R_GUI=no \
      -DSLIC3R_STATIC=ON \
      -DSLIC3R_PCH=OFF \
      -DSLIC3R_BUILD_TESTS=OFF \
      -DSLIC3R_ENABLE_FORMAT_STEP=OFF \
      -DCMAKE_PREFIX_PATH=/opt/deps \
      -DCMAKE_INSTALL_PREFIX=/opt/prusaslicer \
      > /build/slicer-configure.log 2>&1 \
 || { rc=$?; grep -anE '(error|Error|ERROR)( |:)' /build/slicer-configure.log | tail -n 60; \
      tail -n 150 /build/slicer-configure.log; exit "${rc}"; }
RUN build-step slicer cmake --build /build/slicer -j "${JOBS}"
RUN cmake --install /build/slicer
# Debian packages that provide the remaining shared libraries, installed in the runtime stage.
# Fails here if a library cannot be mapped to a package, instead of failing at runtime.
RUN ldd /opt/prusaslicer/bin/prusa-slicer | tee /opt/prusaslicer/ldd.txt \
 && libs="$(awk '$2 == "=>" && $3 ~ /^\// {print $3}' /opt/prusaslicer/ldd.txt | xargs -r realpath)" \
 && : > /opt/prusaslicer/runtime-packages.txt \
 && for lib in ${libs}; do \
      pkg="$(dpkg -S "${lib}" 2>/dev/null | head -n 1 | cut -d: -f1)"; \
      if [ -z "${pkg}" ]; then echo "No Debian package owns ${lib}" >&2; exit 1; fi; \
      echo "${pkg}" >> /opt/prusaslicer/runtime-packages.txt; \
    done \
 && sort -u -o /opt/prusaslicer/runtime-packages.txt /opt/prusaslicer/runtime-packages.txt \
 && cat /opt/prusaslicer/runtime-packages.txt

# ---------------------------------------------------------------------------------------------
# source-pack / source: sources tarball for the GitHub Release (D8). One top-level folder with:
#   PrusaSlicer-<tag>/  upstream PrusaSlicer at the pinned commit (git archive, without the build
#                       script patches). Prebuilt binaries in the upstream tree (Windows GMP/MPFR
#                       libraries, an avrdude driver) are found by file type, removed and listed.
#   deps-download/      every deps source archive the build downloaded
#   build-recipe/       this Dockerfile and build-step.sh, which hold the deps build-script patches
#   MANIFEST.txt        paths relative to the folder; `sha256sum -c MANIFEST.txt` checks the archives
# SHA256SUMS next to the tarball checks the tarball (`sha256sum -c SHA256SUMS`).
# Export: docker build --target source --output type=local,dest=<dir> engine/
# ---------------------------------------------------------------------------------------------
FROM deps AS source-pack
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG PRUSASLICER_TAG=version_2.9.7
ARG PRUSASLICER_COMMIT=450d70dd81c9b8990bc6bc8e690e31f82ddceb11
WORKDIR /pack/pocketslicer-engine-sources-${PRUSASLICER_TAG}
COPY Dockerfile build-step.sh build-recipe/
RUN tree="PrusaSlicer-${PRUSASLICER_TAG}" \
 && mkdir -p "${tree}" \
 && git -C /src/PrusaSlicer archive --format=tar HEAD | tar -x -C "${tree}" \
 && find "${tree}" -type f -print0 | xargs -0 file -N -F ' :::' \
      | awk -F ' ::: ' '$2 ~ /PE32|ELF|Mach-O|ar archive|COFF/ {print $1}' | sort > /pack/removed-binaries.txt \
 && xargs -r -d '\n' rm -f < /pack/removed-binaries.txt \
 && cp -r /build/deps-download deps-download \
 && { echo "# PrusaSlicer ${PRUSASLICER_TAG} commit ${PRUSASLICER_COMMIT}"; \
      echo "# Built by engine/Dockerfile of https://github.com/Undermix96/PocketSlicer (copy in build-recipe/)"; \
      echo "#"; echo "# Prebuilt binaries removed from the upstream tree:"; sed 's/^/#   /' /pack/removed-binaries.txt; \
      echo "#"; echo "# SHA-256 of the deps source archives (check with: sha256sum -c MANIFEST.txt):"; \
      find deps-download -type f -print0 | sort -z | xargs -0 sha256sum; } > MANIFEST.txt \
 && cat MANIFEST.txt
WORKDIR /out
RUN name="pocketslicer-engine-sources-${PRUSASLICER_TAG}" \
 && tar -czf "${name}.tar.gz" -C /pack "${name}" \
 && sha256sum "${name}.tar.gz" | tee SHA256SUMS

FROM scratch AS source
COPY --from=source-pack /out/ /

# ---------------------------------------------------------------------------------------------
# runtime: the engine image (default target). Non-root user; works with a read-only root
# filesystem when the caller passes --datadir on a writable path (see engine/README.md).
# ---------------------------------------------------------------------------------------------
FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS runtime
ARG PRUSASLICER_TAG=version_2.9.7
ARG PRUSASLICER_COMMIT=450d70dd81c9b8990bc6bc8e690e31f82ddceb11
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV LANG=C.UTF-8
COPY --from=slicer /opt/prusaslicer/runtime-packages.txt /tmp/runtime-packages.txt
RUN apt-get update \
 && xargs -r -a /tmp/runtime-packages.txt apt-get install -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* /tmp/runtime-packages.txt
COPY --from=slicer /opt/prusaslicer/bin/ /opt/prusaslicer/bin/
COPY --from=slicer /opt/prusaslicer/resources/ /opt/prusaslicer/resources/
COPY --from=fetch /src/PrusaSlicer/LICENSE /usr/share/licenses/prusaslicer/LICENSE
COPY --from=deps /opt/deps-licenses/ /usr/share/licenses/prusaslicer-deps/
RUN ln -s /opt/prusaslicer/bin/prusa-slicer /usr/local/bin/prusa-slicer \
 && printf '%s\n' \
      "PrusaSlicer ${PRUSASLICER_TAG} (commit ${PRUSASLICER_COMMIT}), console build, AGPL-3.0." \
      "Upstream: https://github.com/prusa3d/PrusaSlicer" \
      "Image build recipe and sources tarball: https://github.com/Undermix96/PocketSlicer (GitHub Releases)." \
      > /usr/share/licenses/prusaslicer/SOURCE.txt \
 && groupadd --system --gid 10001 slicer \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin slicer \
 && ldd /opt/prusaslicer/bin/prusa-slicer | { ! grep -F "not found"; }
# Sanity check that the binary starts: the help header contains "based on Slic3r". The exit code
# of --help is checked by the smoke test, not here, so a surprise there costs no rebuild.
RUN { prusa-slicer --help || true; } | grep -q "based on Slic3r"

LABEL org.opencontainers.image.title="pocketslicer-engine" \
      org.opencontainers.image.description="PrusaSlicer console (CLI) build used by PocketSlicer. Not affiliated with Prusa Research." \
      org.opencontainers.image.source="https://github.com/Undermix96/PocketSlicer" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      io.github.undermix96.pocketslicer.prusaslicer.tag="${PRUSASLICER_TAG}" \
      io.github.undermix96.pocketslicer.prusaslicer.commit="${PRUSASLICER_COMMIT}"

USER 10001:10001
WORKDIR /tmp
CMD ["prusa-slicer", "--help"]
