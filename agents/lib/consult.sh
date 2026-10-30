#!/usr/bin/env bash
# consult.sh — tell the strategist a state change happened (80-strategist-charter, the owner 2026-10-29: "It should be consulted whenever
# we're making changes, to make sure that they're recorded"). Sourced by agents/bin/{row,handoff,commit-push}; docs/strategist-charter.md §2.
#   consult_strategist <repo> <why>   launch `strategist run reconcile --debounce 30 --origin attended --no-push --detach` (to the live
#       session if one is starred, else headless: debounced, lock-guarded, one coalesced trailing run). Best-effort: never fails the
#       caller, prints nothing. Skipped when the caller IS the strategist (agents/lib/role.sh role), so no write of its own loops back.
#       One line per call in agents/state/runs/consult.log. Test seam: STRATEGIST_CONSULT_BIN (the command run instead of agents/bin/strategist).
consult_strategist() {
  local repo=${1:?} why=${2:-} here role bin log
  here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
  role=$(AGENTS_REPO=${AGENTS_REPO:-$repo} "$here/role.sh" role 2>/dev/null || echo interactive)
  log=$repo/agents/state/runs/consult.log
  mkdir -p "$(dirname "$log")" 2>/dev/null || true
  if [ "$role" = strategist ]; then
    printf '%s\tskipped (caller is the strategist)\t%s\n' "$(date -Is)" "$why" >>"$log" 2>/dev/null || true
    return 0
  fi
  bin=${STRATEGIST_CONSULT_BIN:-$here/../bin/strategist}
  printf '%s\t%s\t%s\n' "$(date -Is)" "$role" "$why" >>"$log" 2>/dev/null || true
  "$bin" --repo "$repo" run reconcile --debounce 30 --origin attended --no-push --detach >>"$log" 2>&1 </dev/null || true
  return 0
}
