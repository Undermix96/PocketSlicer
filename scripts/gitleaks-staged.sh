#!/usr/bin/env bash
# Pre-commit secret scan of the staged changes (D14).
# git runs on the host and the diff goes to gitleaks on stdin, so the scan does not depend on how
# .git is laid out (worktrees, Windows paths). A docker or git failure fails the hook: never open.
set -euo pipefail
# shellcheck source=scripts/tool-images.sh
source "$(dirname "$0")/tool-images.sh"
git diff --cached --no-color --no-ext-diff \
  | docker run --rm -i "${GITLEAKS_IMAGE}" stdin --redact --verbose --exit-code 1
