#!/usr/bin/env bash
# The lint checks CI runs (D14), runnable locally from Git Bash or Linux: bash scripts/lint.sh
# 1. gitleaks over the whole git history  2. shellcheck on tracked *.sh  3. hadolint on Dockerfiles
# 4. actionlint on the GitHub Actions workflows.
# Exits non-zero if any check fails; all checks run and report before exiting.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit 2
# shellcheck source=scripts/tool-images.sh
source scripts/tool-images.sh

# Docker bind mounts from Git Bash need a Windows path and no MSYS path conversion.
if pwd -W > /dev/null 2>&1; then
  repo="$(pwd -W)"
  export MSYS_NO_PATHCONV=1
else
  repo="$(pwd)"
fi
# Worktrees have a .git file pointing outside the checkout: the container could not read it.
if [ ! -d .git ]; then
  echo "lint: run from the main checkout, not a git worktree (.git must be a directory)." >&2
  exit 2
fi

status=0

echo "== gitleaks (git history)"
log="$(docker run --rm -v "${repo}:/repo" "${GITLEAKS_IMAGE}" git /repo --redact --verbose --no-color 2>&1)"
rc=$?
echo "${log}"
# gitleaks exits 0 when git itself fails inside the container: treat that as a failure.
if [ "${rc}" -ne 0 ] || grep -q " ERR " <<< "${log}" || ! grep -Eq "[1-9][0-9]* commits scanned" <<< "${log}"; then
  echo "lint: gitleaks failed or scanned no commits." >&2
  status=1
fi

echo "== shellcheck"
mapfile -d '' -t shell_files < <(git ls-files -z -- '*.sh')
if [ "${#shell_files[@]}" -eq 0 ]; then
  echo "No shell scripts."
elif ! docker run --rm -v "${repo}:/mnt" -w /mnt "${SHELLCHECK_IMAGE}" -x "${shell_files[@]}"; then
  status=1
fi

echo "== hadolint"
mapfile -d '' -t docker_files < <(git ls-files -z -- \
  ':(glob)**/Dockerfile' ':(glob)**/Dockerfile.*' ':(glob)**/*.Dockerfile' ':(glob)**/Containerfile' \
  ':(exclude,glob)**/*.dockerignore')
if [ "${#docker_files[@]}" -eq 0 ]; then echo "No Dockerfiles."; fi
for f in "${docker_files[@]}"; do
  echo "-- ${f}"
  if ! docker run --rm -i -v "${repo}/.hadolint.yaml:/.config/hadolint.yaml:ro" "${HADOLINT_IMAGE}" \
       hadolint - < "${f}"; then
    status=1
  fi
done

echo "== actionlint"
if ! docker run --rm -v "${repo}:/repo" -w /repo "${ACTIONLINT_IMAGE}" -no-color -oneline; then
  status=1
fi

exit "${status}"
