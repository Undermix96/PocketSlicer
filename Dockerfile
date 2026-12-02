# PocketSlicer app image: FastAPI backend + the built web app (frontend/) on top of the engine image (D5).
# Python 3.15 is installed with uv from the lockfile (D17). Configuration comes only from the
# environment at container creation (D16): see .env.example and compose.example.yaml.
# No authentication until P6 (D10): publish the port only on a LAN or behind a VPN.
#
# Targets:
#   app   the published image (default, last stage)
#   test  app + dev dependencies + tests; `docker run` it to test against the real engine
#
# Local test build (test VM, on top of the loaded engine image; D6: no PrusaSlicer compilation):
#   docker build --build-arg ENGINE_IMAGE=pocketslicer-engine:2.9.7-test -t pocketslicer:dev .

ARG ENGINE_IMAGE=pocketslicer-engine:2.9.7-test

# The web app (D43): Node only here, the image ships the static build.
FROM node:26.14.0-trixie-slim@sha256:0266f6c9d930c7e62881a56f737231ea23fc02b0e96703da0784a09032f71389 AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f AS uv

# hadolint ignore=DL3006
FROM ${ENGINE_IMAGE} AS base
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
# Root only to install Python; the final stages (test, app) switch back to uid 10001.
# hadolint ignore=DL3002
USER root
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    PATH=/opt/venv/bin:$PATH
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY .python-version pyproject.toml uv.lock ./
RUN uv python install \
 && uv sync --frozen --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist ./frontend

FROM base AS test
RUN uv sync --frozen
COPY tests ./tests
# The texts, the generated catalogue and the decoders are checked by the Python tests.
COPY frontend/src ./frontend/src
COPY docs/design/prusaslicer-parameters.csv ./docs/design/prusaslicer-parameters.csv
COPY engine/test/fixtures ./engine/test/fixtures
ENV POCKETSLICER_REAL_ENGINE=1
USER 10001:10001
ENTRYPOINT ["pytest", "-p", "no:cacheprovider", "-q"]

FROM base AS app
# Release version shown in the UI (D19); "dev" for local builds.
ARG APP_VERSION=dev
RUN rm /usr/local/bin/uv \
 && mkdir -p /data /profiles \
 && chown 10001:10001 /data
ENV PROFILES_DIR=/profiles \
    DATA_DIR=/data \
    FRONTEND_DIR=/app/frontend \
    POCKETSLICER_VERSION=${APP_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
LABEL org.opencontainers.image.title="pocketslicer" \
      org.opencontainers.image.description="Self-hosted mobile web slicer using the PrusaSlicer engine. Not affiliated with Prusa Research. No authentication: LAN/VPN only." \
      org.opencontainers.image.source="https://github.com/Undermix96/PocketSlicer" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["pocketslicer-healthcheck"]
CMD ["pocketslicer"]
