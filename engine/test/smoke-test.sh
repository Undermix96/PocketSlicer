#!/usr/bin/env bash
# PocketSlicer engine smoke test (P1). Runs INSIDE the smoke image built by engine/test/Dockerfile,
# started with the hardened `docker run` from engine/test/README.md.
# Each check prints PASS or FAIL; the script exits 1 if any check fails.
# The FINDINGS section at the end is the raw material for docs/ENGINE.md (R9).
# Fixtures are invented (engine/test/fixtures/README.md).
set -uo pipefail

FIX=/smoke/fixtures
WORK=/tmp/smoke
DATADIR=/tmp/prusaslicer-datadir
mkdir -p "${WORK}" "${DATADIR}"

BIN="$(readlink -f "$(command -v prusa-slicer)")"
PS=(prusa-slicer --datadir "${DATADIR}")
PRINTER=(--load "${FIX}/printer-invented.ini")

passed=0
failed=0
findings=""

pass() { echo "PASS  $1"; passed=$((passed + 1)); }
fail() { echo "FAIL  $1${2:+ — $2}"; failed=$((failed + 1)); }
note() { findings+="$1"$'\n'; }

# Every slicer run is limited to TIMEOUT seconds; a hang reports exit 124 instead of blocking.
TIMEOUT="${SMOKE_TIMEOUT:-600}"
case "${TIMEOUT}" in
  ''|*[!0-9]*|0) echo "SMOKE_TIMEOUT must be a positive integer (seconds), got '${TIMEOUT}'" >&2; exit 2 ;;
esac

# Runs the slicer, keeps its output in ${WORK}/<name>.log, sets RC and SECS.
run_slicer() {
  local name="$1"; shift
  local start end
  start="$(date +%s.%N)"
  timeout -k 30 "${TIMEOUT}" "${PS[@]}" "$@" > "${WORK}/${name}.log" 2>&1
  RC=$?
  end="$(date +%s.%N)"
  SECS="$(awk -v a="${start}" -v b="${end}" 'BEGIN { printf "%.1f", b - a }')"
  note "${name}: exit ${RC}, ${SECS} s"
}

# A plain-text G-code file with at least one move.
is_gcode() { [ -s "$1" ] && grep -q '^G1 ' "$1"; }

echo "== PocketSlicer engine smoke test"
echo "binary: ${BIN}"

# 1. Help: exit code 0 and version 2.9.7 in the header.
timeout -k 10 60 "${PS[@]}" --help > "${WORK}/help.txt" 2>&1
rc=$?
header="$(head -n 1 "${WORK}/help.txt")"
note "help: exit ${rc}, header: ${header}"
if [ "${rc}" -eq 0 ] && grep -q '2\.9\.7' <<< "${header}"; then
  pass "1 help exits 0 and reports 2.9.7"
else
  fail "1 help exits 0 and reports 2.9.7" "exit ${rc}, header '${header}'"
fi

# 2. Shared libraries: ldd can inspect the binary and every library resolves.
ldd "${BIN}" > "${WORK}/ldd.txt" 2>&1
rc=$?
note "ldd (exit ${rc}):"$'\n'"$(cat "${WORK}/ldd.txt")"
note "binary size: $(stat -c %s "${BIN}" 2> /dev/null) bytes"
if [ "${rc}" -ne 0 ]; then
  fail "2 all shared libraries resolve" "ldd exit ${rc}: $(head -n 1 "${WORK}/ldd.txt")"
elif grep -q 'not found' "${WORK}/ldd.txt"; then
  fail "2 all shared libraries resolve" "$(grep 'not found' "${WORK}/ldd.txt" | tr '\n' ' ')"
else
  pass "2 all shared libraries resolve"
fi

# 3. One STL with the invented printer profile.
run_slicer single --export-gcode "${PRINTER[@]}" --output "${WORK}/single.gcode" "${FIX}/cube-20mm-invented.stl"
if [ "${RC}" -eq 0 ] && is_gcode "${WORK}/single.gcode"; then
  pass "3 one STL sliced"
else
  fail "3 one STL sliced" "exit ${RC}, see log below"; tail -n 20 "${WORK}/single.log"
fi

# 4. Two STLs on one plate: one G-code with two labelled objects at different centres.
#    In 2.9.7 each input file becomes its own model and every model is written to the same
#    --output, so without --merge the last file wins (source: src/CLI/LoadPrintData.cpp,
#    ProcessActions.cpp). --merge reads the dont_arrange option even when it is not set
#    (ProcessTransform.cpp), so it may crash; with --no-dont-arrange it may skip arranging. The
#    variants are measured here; the check passes if one of the --merge variants works.
two_objects() { # <gcode> -> prints "<names> <centres>"
  local defines n c
  defines="$(grep '^EXCLUDE_OBJECT_DEFINE ' "$1" 2> /dev/null)"
  n="$(grep -oE "NAME='[^']*'" <<< "${defines}" | sort -u | wc -l)"
  c="$(grep -oE 'CENTER=[^ ]+' <<< "${defines}" | sort -u | wc -l)"
  echo "${n} ${c}"
}
MERGE=()
check4="FAIL"
for variant in nomerge merge mergenoarr; do
  case "${variant}" in
    nomerge) opts=() ;;
    merge) opts=(--merge) ;;
    mergenoarr) opts=(--merge --no-dont-arrange) ;;
  esac
  run_slicer "two-${variant}" --export-gcode "${PRINTER[@]}" "${opts[@]}" --output "${WORK}/two-${variant}.gcode" \
    "${FIX}/cube-20mm-invented.stl" "${FIX}/pyramid-15mm-invented.stl"
  read -r names centers <<< "$(two_objects "${WORK}/two-${variant}.gcode")"
  note "two STLs, ${variant} (${opts[*]:-no options}): ${names} names, ${centers} centres"
  note "$(grep '^EXCLUDE_OBJECT_DEFINE ' "${WORK}/two-${variant}.gcode" 2> /dev/null | sed -E 's/ POLYGON=.*//')"
  [ "${RC}" -eq 0 ] || note "$(tail -n 3 "${WORK}/two-${variant}.log")"
  if [ "${variant}" != "nomerge" ] && [ "${check4}" = "FAIL" ] && [ "${RC}" -eq 0 ] \
     && is_gcode "${WORK}/two-${variant}.gcode" && [ "${names}" -ge 2 ] && [ "${centers}" -ge 2 ]; then
    check4="${variant}"
    MERGE=("${opts[@]}")
  fi
done
if [ "${check4}" != "FAIL" ]; then
  pass "4 two STLs arranged into one G-code (${MERGE[*]})"
else
  fail "4 two STLs arranged into one G-code" "no --merge variant gave 2 objects at different centres"
fi

# 5. 3MF: export a plate as 3MF, then slice the 3MF.
run_slicer export3mf --export-3mf "${PRINTER[@]}" --output "${WORK}/plate.3mf" "${FIX}/cube-20mm-invented.stl"
rc_export="${RC}"
run_slicer from3mf --export-gcode "${PRINTER[@]}" --output "${WORK}/from3mf.gcode" "${WORK}/plate.3mf"
if [ "${rc_export}" -eq 0 ] && [ -s "${WORK}/plate.3mf" ] && [ "${RC}" -eq 0 ] && is_gcode "${WORK}/from3mf.gcode"; then
  pass "5 3MF exported and sliced"
else
  fail "5 3MF exported and sliced" "export exit ${rc_export}, slice exit ${RC}"
  tail -n 20 "${WORK}/export3mf.log" "${WORK}/from3mf.log"
fi

# 6. Two --load files: the later one wins.
run_slicer twoloads --export-gcode "${PRINTER[@]}" --load "${FIX}/override-invented.ini" \
  --output "${WORK}/twoloads.gcode" "${FIX}/cube-20mm-invented.stl"
lh="$(grep -m 1 '^; layer_height = ' "${WORK}/twoloads.gcode" 2> /dev/null)"
note "two --load: ${lh}"
if [ "${RC}" -eq 0 ] && [ "${lh}" = "; layer_height = 0.3" ]; then
  pass "6 later --load overrides earlier one"
else
  fail "6 later --load overrides earlier one" "exit ${RC}, got '${lh}'"
fi

# 7. A CLI option overrides the loaded profile.
run_slicer cliopt --export-gcode "${PRINTER[@]}" --layer-height 0.15 \
  --output "${WORK}/cliopt.gcode" "${FIX}/cube-20mm-invented.stl"
lh="$(grep -m 1 '^; layer_height = ' "${WORK}/cliopt.gcode" 2> /dev/null)"
note "--layer-height 0.15: ${lh}"
if [ "${RC}" -eq 0 ] && [ "${lh}" = "; layer_height = 0.15" ]; then
  pass "7 CLI option overrides the profile"
else
  fail "7 CLI option overrides the profile" "exit ${RC}, got '${lh}'"
fi

# 8. Statistics comments for the UI: estimated time and filament used.
stats="$(grep -E '^; (estimated printing time|estimated first layer printing time|filament used|total filament used)' "${WORK}/single.gcode" 2> /dev/null)"
note "stats lines in single.gcode:"$'\n'"${stats}"
if grep -q '^; estimated printing time' <<< "${stats}" && grep -q '^; filament used \[mm\]' <<< "${stats}" \
   && grep -q '^; filament used \[g\]' <<< "${stats}"; then
  pass "8 time and filament statistics present"
else
  fail "8 time and filament statistics present"
fi

# 9. A malformed STL fails cleanly: exit code 1..123 (not 124/125 timeout, 126/127 "cannot run",
#    not a signal),
#    an error message, and no G-code. Upstream may also exit 0 on some errors (process_actions
#    returns bool but uses `return 1` for errors), which is why checks 3-7 look for the G-code.
run_slicer malformed --export-gcode "${PRINTER[@]}" --output "${WORK}/malformed.gcode" "${FIX}/malformed-invented.stl"
note "malformed STL output (last 5 lines):"$'\n'"$(tail -n 5 "${WORK}/malformed.log")"
if [ "${RC}" -ge 1 ] && [ "${RC}" -le 123 ] && [ -s "${WORK}/malformed.log" ] && [ ! -s "${WORK}/malformed.gcode" ]; then
  pass "9 malformed STL rejected"
else
  fail "9 malformed STL rejected" "exit ${RC}"
fi

# 10. The run is hardened as the app will be: non-root, read-only root filesystem, no
#     capabilities, no-new-privileges, no network. All slicing above ran under these conditions.
#     Probes: the root mount options (a non-root user cannot write to / even when it is rw) and
#     the capability bounding set (CapEff is 0 for any non-root user; CapBnd only with --cap-drop ALL).
uid="$(id -u)"
rootfs="$(awk '$2 == "/" {split($4, o, ","); print o[1]}' /proc/self/mounts | tail -n 1)"
capbnd="$(awk '/^CapBnd:/ {print $2}' /proc/self/status)"
nnp="$(awk '/^NoNewPrivs:/ {print $2}' /proc/self/status)"
ifaces="$(find /sys/class/net -mindepth 1 -maxdepth 1 -printf '%f ' 2> /dev/null)"
note "hardening: uid ${uid}, rootfs ${rootfs}, CapBnd ${capbnd}, NoNewPrivs ${nnp}, interfaces: ${ifaces}"
if [ "${uid}" -ne 0 ] && [ "${rootfs}" = "ro" ] && [ "${capbnd}" = "0000000000000000" ] \
   && [ "${nnp}" = "1" ] && [ "${ifaces}" = "lo " ]; then
  pass "10 hardened run"
else
  fail "10 hardened run" "uid ${uid}, rootfs ${rootfs}, CapBnd ${capbnd}, NoNewPrivs ${nnp}, interfaces '${ifaces}'"
fi

echo
echo "== FINDINGS (for docs/ENGINE.md, $(date -u +%Y-%m-%d))"
printf '%s' "${findings}"
echo
echo "== RESULT: ${passed} passed, ${failed} failed"
[ "${failed}" -eq 0 ]
