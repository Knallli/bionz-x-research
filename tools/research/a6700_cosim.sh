#!/bin/bash
# DEPRECATED (P-004 R2): thin wrapper kept for one release.  The launcher is
# tools/research/a6700_runspec.py (typed run spec); a6700_gate_run writes the spec and calls it directly.
# This wrapper accepts the old environment contract (QBIN, A6700_PY, A6700_RUNS, RUNPFX, A6700_PAIR_ROOT,
# CP_BACKUP, NOR_IMAGE, IDT_PRELOAD, AP_STANDINS, CP_MORE, AP_MORE, GATES + A6700_GATE_PLUGIN/CP_GATES/
# AP_GATES, LEGACY_RUNG_QEMU, A6700_REBIND_*) and turns it into a run spec (`a6700_runspec from-env`).
#
# usage: tools/research/a6700_cosim.sh [--env-file FILE] NAME BUDGET_GUEST_S [a6700_link_harness args...]
#   --env-file FILE  shell assignments sourced first (the format a6700_gate_run wrote before the run spec)
# The recorded rebind of a rung is read from <rung>/layout-rebind.json; LEGACY_RUNG_QEMU needs such a
# record (or explicit A6700_REBIND_DROPPED_* lists).  E9211 still applies: a claim that execution stops
# needs one run without gdbstub or single-stepping.
set -u
if [ "${1:-}" = --env-file ]; then
  ENV_FILE=${2:?--env-file needs a file}; shift 2
  [ -r "$ENV_FILE" ] || { echo "env file not readable: $ENV_FILE" >&2; exit 2; }
  set -a; . "$ENV_FILE" || { echo "env file failed: $ENV_FILE" >&2; exit 2; }; set +a
fi
REPO=$(cd "$(dirname "$0")/../.." && pwd)
PY=${A6700_PY:-${A6400_VENV:+$A6400_VENV/bin/python}}
PY=${PY:-$REPO/venv/bin/python}
cd "$REPO" || exit 2
exec "$PY" -m tools.research.a6700_runspec from-env "$@"
