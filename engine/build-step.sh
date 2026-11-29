#!/usr/bin/env bash
# Runs one long engine build step with its output in a log file (engine/Dockerfile).
# BuildKit clips fast output (about 200 KiB/s per step), so a compiler error can be missing from
# the build log. On failure this prints the error lines and the end of the full log. The full log
# under /build/logs survives only for steps that succeed: BuildKit discards a failed step's layer.
# Usage: build-step <name> <command> [args...]
set -uo pipefail

if [ "$#" -lt 2 ]; then
  echo "usage: build-step <name> <command> [args...]" >&2
  exit 2
fi
name="$1"
shift
log="/build/logs/${name}.log"
mkdir -p /build/logs

echo "=== ${name}: $* (log: ${log})"
start="$(date +%s)"
"$@" > "${log}" 2>&1
rc=$?
echo "=== ${name}: exit ${rc} after $(( $(date +%s) - start )) s"

if [ "${rc}" -ne 0 ]; then
  echo "=== ${name} FAILED. Lines that look like errors (last 60):"
  grep -anE '(error|Error|ERROR)( |:)|\*\*\*|Killed|fatal' "${log}" | tail -n 60
  echo "=== ${name}: last 150 lines of ${log}"
  tail -n 150 "${log}"
fi
exit "${rc}"
