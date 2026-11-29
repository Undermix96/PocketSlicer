# Smoke test image for the engine (P1). Starts FROM a locally loaded engine image (D5), so no
# PrusaSlicer compilation happens here (D6). Usage: engine/test/README.md.
ARG ENGINE_IMAGE=pocketslicer-engine:2.9.7-test
# hadolint ignore=DL3006
FROM ${ENGINE_IMAGE}
COPY fixtures/ /smoke/fixtures/
COPY smoke-test.sh /smoke/smoke-test.sh
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["/bin/bash", "/smoke/smoke-test.sh"]
