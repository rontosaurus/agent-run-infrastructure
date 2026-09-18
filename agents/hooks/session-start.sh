#!/usr/bin/env bash
# SessionStart hook — H5: register this session and print framework context for the model.
set -u
REPO=/home/agent/framework
REG="$REPO/agents/state/sessions"
mkdir -p "$REG"
in="$(cat)"
sid="$(printf '%s' "$in" | jq -r '.session_id // empty')"
cwd="$(printf '%s' "$in" | jq -r '.cwd // empty')"
src="$(printf '%s' "$in" | jq -r '.source // "startup"')"
role="${AGENT_ROLE:-interactive}"
init="${AGENT_INITIATIVE:--}"
# find the claude process above us
pid=$PPID; cpid=""
for _ in 1 2 3 4 5 6; do
  [ "$pid" -le 1 ] && break
  if tr '\0' ' ' < /proc/$pid/cmdline 2>/dev/null | grep -q 'claude'; then cpid=$pid; break; fi
  pid=$(awk '{print $4}' /proc/$pid/stat 2>/dev/null || echo 1)
done
# prune dead registrations
for f in "$REG"/*.json; do
  [ -e "$f" ] || continue
  p=$(jq -r '.pid // 0' "$f"); [ "$p" -gt 0 ] && kill -0 "$p" 2>/dev/null || rm -f "$f"
done
if [ -n "$sid" ]; then
  jq -n --arg sid "$sid" --arg role "$role" --arg init "$init" --arg cwd "$cwd" --arg src "$src" \
     --arg pid "${cpid:-0}" --arg t "$(date -Is)" \
     '{session_id:$sid, role:$role, initiative:$init, cwd:$cwd, source:$src, pid:($pid|tonumber), started:$t}' \
     > "$REG/$sid.json"
fi
# context for the model (kept short)
echo "## Agent framework (spec 80) — session context"
echo "This session: role=$role initiative=$init. Tables: agents/ROUTING.md. Hooks H1/H2/H4 are active on Bash."
n=$(ls "$REG"/*.json 2>/dev/null | wc -l)
if [ "$n" -gt 1 ]; then
  echo "Other LIVE sessions on node1 (do not fight them — the 08-11 lesson):"
  for f in "$REG"/*.json; do
    s=$(jq -r '.session_id' "$f"); [ "$s" = "$sid" ] && continue
    jq -r '"- \(.role) \(.initiative) since \(.started) cwd=\(.cwd)"' "$f"
  done
fi
ov="$REPO/agents/state/overlord.md"
if [ -f "$ov" ] && [ "$role" = "interactive" ]; then
  echo "Overlord state (head of agents/state/overlord.md):"
  awk '/^## Open initiatives/,/^## Recently closed/' "$ov" | grep -E '^\|' | grep -vE '^\|[- |]+$' | head -12 | sed 's/^/  /'
fi
dl="$REPO/agents/state/drift.log"
[ -f "$dl" ] && { c=$(grep -vc '^#' "$dl"); echo "Drift lines total: $c (last: $(grep -v '^#' "$dl" | tail -1 | cut -c1-120))"; }
exit 0
