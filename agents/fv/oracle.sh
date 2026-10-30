#!/bin/bash
# oracle.sh — the reproducible guard-oracle run (agents/fv/ORACLE.md). usage: oracle.sh up | selftest | run [--seed N --examples N …] | regress [--write-baseline] | down
# Fixed defaults = the committed run: seed 20261029, 300 examples per role. Everything runs `nice -n 19`; generated commands execute ONLY in the fv-sandbox pod.
# regress = the merge gate's mode: roles coordinator,strategist,worker,scout; seed 20261029; REGRESS_N generated (default 100) + the 73-command corpus per role,
# fingerprints compared to agents/fv/baseline.json. Exit 0 PASS · 1 new violation · 3 unavailable (venv / pod / egress probe / oracle errors) — fail closed, waivable.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); PY=${FV_PY:-$HOME/opt/fv-venv/bin/python}
case "${1:-run}" in
  up) nice -n 19 "$H/sandbox/sandbox.sh" up ;;
  down) "$H/sandbox/sandbox.sh" down ;;
  selftest) nice -n 19 "$PY" -I "$H/oracle.py" selftest ;;
  run) shift; nice -n 19 "$PY" -I "$H/oracle.py" run "$@" ;;
  regress) shift
    [ -x "$PY" ] || { echo "fv: oracle UNAVAILABLE: venv $PY missing (rebuild: agents/fv/README.md, requirements.freeze)" >&2; exit 3; }
    mkdir -p /tmp/claude-agent; exec 9>/tmp/claude-agent/fv-oracle.lock   # one oracle run at a time: the scratch tree and the pod are shared
    flock -w 600 9 || { echo "fv: oracle UNAVAILABLE: another oracle run holds the sandbox for >10 min" >&2; exit 3; }
    if ! kubectl -n fv-sandbox get pod oracle -o jsonpath='{.status.phase}' 2>/dev/null | grep -qx Running; then
      "$H/sandbox/sandbox.sh" up >&2 || { echo "fv: oracle UNAVAILABLE: sandbox pod could not be brought up" >&2; exit 3; }; fi
    rc=0; nice -n 19 "$PY" -I "$H/oracle.py" run --regress --roles coordinator,strategist,worker,scout --seed 20261029 --examples "${REGRESS_N:-70}" --seed-cmds 150 "$@" || rc=$?
    [ "$rc" -le 3 ] || rc=3; exit "$rc" ;;
  *) echo "usage: oracle.sh up|selftest|run [oracle.py run args]|regress [--write-baseline]|down" >&2; exit 2 ;;
esac
