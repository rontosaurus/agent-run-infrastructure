#!/usr/bin/env bash
# ledger.sh — the headless-run ledger lines, shared by agents/bin/tick and agents/bin/strategist run (80-status-owner:
# lifted out of tick, not forked). Source it, then:
#   ledger_result <stream.jsonl>                       -> prints {"cost","turns","duration_s","subtype"} JSON on stdout
#   ledger_costs <id> <model> <result-json> [origin]   -> appends the costs.tsv row (header created if missing)
#   ledger_plan <id> <stream.jsonl>                    -> appends the plan-usage.tsv reading, if the stream carried one
#   ledger_reserve <ledger> <id> <model> <usd> <origin> <key>   -> appends a `reserved` row (cost = usd, col 9 = key). The CALLER holds
#                                                     `flock <ledger>` across `ceiling --reserve` and this call (agents/bin/dispatch; F5)
#   ledger_settle <ledger> <id> <model> <result-json> <origin> <key>  -> appends the settle row for <key>: the run's actual cost, or — cost
#                                                     null (no result event) — a null that leaves the reservation counted (F7, fail closed)
# Every write is one `>>` of one line (append-only; five writers share costs.tsv unlocked — rows are never rewritten).
# Callers set REPO (the clone whose agents/state is the ledger).
ledger_result() {
  local r
  r=$(jq -cR 'fromjson? | select(.type=="result") | {cost:(.total_cost_usd//null),turns:(.num_turns//null),duration_s:((.duration_ms//0)/1000|floor),subtype:(.subtype//null),is_error:(.is_error//false)}' "$1" 2>/dev/null | tail -1)
  [ -n "$r" ] || r='{"cost":null,"turns":null,"duration_s":null,"subtype":"no-result-event"}'
  printf '%s\n' "$r"
}
ledger_costs() { # id model result-json [origin]
  local f="$REPO/agents/state/costs.tsv"
  [ -f "$f" ] || printf 'ts\tid\tmodel\tturns\tcost_usd\tduration_s\tsubtype\torigin\n' > "$f"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$2" "$(jq -r .turns <<<"$3")" "$(jq -r .cost <<<"$3")" "$(jq -r .duration_s <<<"$3")" "$(jq -r .subtype <<<"$3")" "${4:-unattended}" >> "$f"
}
ledger_plan() { # id stream
  jq -r 'select(.type=="rate_limit_event" and (.rate_limit_info.unifiedWindows.seven_day.utilization != null)) | .rate_limit_info.unifiedWindows | [(.five_hour.utilization // ""), (.five_hour.resetsAt // ""), (.seven_day.utilization // ""), (.seven_day.resetsAt // "")] | @tsv' "$2" 2>/dev/null | tail -1 | sed "s|^|$(date -Is)\t$1\t|" >> "$REPO/agents/state/plan-usage.tsv" || true
}
ledger_reserve() { # ledger id model usd origin key
  printf '%s\t%s\t%s\tnull\t%s\tnull\treserved\t%s\t%s\n' "$(date -Is)" "$2" "$3" "$4" "$5" "$6" >> "$1"
}
ledger_settle() { # ledger id model result-json origin key
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$2" "$3" "$(jq -r .turns <<<"$4")" "$(jq -r .cost <<<"$4")" "$(jq -r .duration_s <<<"$4")" "$(jq -r .subtype <<<"$4")" "$5" "$6" >> "$1"
}
