#!/usr/bin/env bash
# run.sh [cfg…] — model-check every config in agents/fv (what `agents/bin/eval tla` runs). No model calls; nice -n 19 (tla.sh).
#   <Module>[-x].cfg   main config: TLC must exit 0 — every property it lists is checked and holds.
#   find-<Module>-x.cfg  a counterexample on the REAL protocol (a finding): TLC must exit non-zero naming the `EXPECT:` property.
#   mut-<Module>-x.cfg   a mutation that removes one mechanism (non-vacuity): same rule as find-.
# Exit 0 only when every config behaves as its kind says. Toolchain: agents/fv/install.sh.
set -uo pipefail
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
cd "$here"
[ -x "$HOME/opt/tla/jre/bin/java" ] && [ -f "$HOME/opt/tla/tla2tools.jar" ] || { echo "eval tla: toolchain missing — run agents/fv/install.sh" >&2; exit 2; }
cfgs=("$@"); [ ${#cfgs[@]} -gt 0 ] || mapfile -t cfgs < <(ls ./*.cfg | sed 's|^\./||' | sort)
fail=0
for c in "${cfgs[@]}"; do
  base=${c#find-}; base=${base#mut-}; mod=${base%%[-.]*}
  out=$("$here/tla.sh" "$mod.tla" "$c" 2>&1); rc=$?
  states=$(grep -oE '[0-9]+ distinct states found' <<<"$out" | tail -1)
  case "$c" in
    find-*|mut-*)
      kind=${c%%-*}; exp=$(sed -n 's/^\\\* EXPECT: //p' "$c" | head -1)
      if grep -q "^PROPERTIES.*\b$exp\b" "$c"; then pat="Temporal properties were violated"; else pat="Invariant $exp is violated"; fi
      if [ "$rc" -ne 0 ] && grep -q "$pat" <<<"$out"; then
        steps=$(grep -cE '^State [0-9]+:' <<<"$out")
        printf 'PASS %-8s %-34s %s violated (counterexample, %s states in trace)\n' "$kind" "$c" "$exp" "$steps"
      else
        printf 'FAIL %-8s %-34s expected %s violated; rc=%s %s\n' "$kind" "$c" "$exp" "$rc" "$(grep -m1 -E 'Error|violated' <<<"$out")"; fail=1
      fi ;;
    *)
      props=$(grep -E '^(INVARIANTS|PROPERTIES)' "$c" | sed -E 's/^(INVARIANTS|PROPERTIES) //' | tr '\n' ' ')
      if [ "$rc" -eq 0 ] && grep -q "No error has been found" <<<"$out"; then
        printf 'PASS main     %-34s checked: %s· %s\n' "$c" "$props" "$states"
      else
        printf 'FAIL main     %-34s rc=%s %s\n' "$c" "$rc" "$(grep -m1 -E 'Error|violated' <<<"$out")"; fail=1
      fi ;;
  esac
done
exit $fail
