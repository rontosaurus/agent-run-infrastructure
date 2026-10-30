#!/usr/bin/env bash
# Run TLC on one config: tla.sh <Module.tla> <config.cfg>. Exit code = TLC's.
set -euo pipefail
[[ $# -eq 2 ]] || { echo "usage: $0 <Module.tla> <config.cfg>" >&2; exit 2; }
TLA=$(realpath "$1"); CFG=$(realpath "$2")
META=$(mktemp -d /tmp/tlc-meta.XXXXXX)
trap 'rm -rf "$META"' EXIT
cd "$(dirname "$TLA")"
rc=0
nice -n 19 "$HOME/opt/tla/jre/bin/java" -XX:+UseParallelGC -Xmx2g \
  -cp "$HOME/opt/tla/tla2tools.jar" tlc2.TLC -workers 2 -deadlock \
  -metadir "$META" -config "$CFG" "$(basename "$TLA")" || rc=$?
exit "$rc"
