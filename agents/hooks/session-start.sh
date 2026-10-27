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
# 80-coordinator-live: on a resume/clear the role guard's role file for this session id already exists; use it as the role (printed, carry choice).
# (SessionStart runs BEFORE the first prompt, so on a first start no file exists yet - this only helps resumes. Never fails.)
RF="/home/agent/.local/state/infra-role-guard/roles/$sid"   # outside the repo since 2026-10-26
if [ -z "${AGENT_ROLE:-}" ] && [ -n "$sid" ] && [ -r "$RF" ]; then
  r="$(head -c 32 "$RF" 2>/dev/null | tr -cd 'a-z')"
  [ -n "$r" ] && { role="$r"; rf="$r"; }
fi
init="${AGENT_INITIATIVE:--}"
# find the claude CLI process above us (never a substring match on cmdline: the hook's own wrapper shell mentions /home/agent/...claude...)
CSD="$HOME/.claude/sessions"; CVD="$HOME/.local/share/claude/versions"
[ "${AGENTS_TEST:-}" = 1 ] && { CSD="${CLAUDE_SESSIONS_DIR:-$CSD}"; CVD="${CLAUDE_VERSIONS_DIR:-$CVD}"; }   # overrides only under the test flag
cpid=""; fb=""; pid=$PPID
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  [ "$pid" -gt 1 ] 2>/dev/null || break
  if [ -n "$sid" ] && [ "$(jq -r '.sessionId // empty' "$CSD/$pid.json" 2>/dev/null)" = "$sid" ]; then cpid=$pid; break; fi
  if [ -z "$fb" ]; then
    ex=$(readlink "/proc/$pid/exe" 2>/dev/null); a0=$(tr '\0' '\n' < /proc/$pid/cmdline 2>/dev/null | head -n1)
    case "$ex" in "$CVD"/*) fb=$pid ;; *) [ "${a0##*/}" = claude ] && fb=$pid ;; esac
  fi
  pid=$(awk '{print $4}' /proc/$pid/stat 2>/dev/null || echo 1)
done
[ -n "$cpid" ] || cpid=$fb
# prune dead registrations
for f in "$REG"/*.json; do
  [ -e "$f" ] || continue
  p=$(jq -r '.pid // 0' "$f"); [ "$p" -gt 0 ] && kill -0 "$p" 2>/dev/null || rm -f "$f"
done
if [ -n "$sid" ]; then
  # /clear or resume in the same CLI process: same pid, new sid - drop the superseded entries (they would survive kill -0)
  if [ "${cpid:-0}" -gt 0 ] 2>/dev/null; then
    for f in "$REG"/*.json; do
      [ -e "$f" ] || continue
      [ "$f" = "$REG/$sid.json" ] && continue
      [ "$(jq -r '.pid // 0' "$f" 2>/dev/null)" = "$cpid" ] && rm -f "$f"
    done
  fi
  jq -n --arg sid "$sid" --arg role "$role" --arg init "$init" --arg cwd "$cwd" --arg src "$src" \
     --arg pid "${cpid:-0}" --arg t "$(date -Is)" \
     '{session_id:$sid, role:$role, initiative:$init, cwd:$cwd, source:$src, pid:($pid|tonumber), started:$t}' \
     > "$REG/$sid.json"
fi
# context for the model (kept short)
echo "## Agent framework (spec 80) — session context"
echo "This session: role=$role initiative=$init. Tables: agents/ROUTING.md. Hooks H1/H2/H4 are active on Bash."
[ "$role" = interactive ] && echo "Routing: an 'is X working?' / 'X found nothing' question about a service is an INCIDENT — /adjutant (alias /overlord) → on-call first, before any by-hand diagnosis (nas3-outage 09-30: an hour lost)."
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
  # id + status only (review 4, 2026-09-30: the full cells put ~10 KB into every session on node1)
  echo "Open initiatives (agents/state/overlord.md — read it for detail):"
  awk -F'|' '/^## /{inopen=($0 ~ /^## Open initiatives/)} inopen && /^\|/ && $0 !~ /^\|[- |]+$/ {
      if (!sc) { for (i=1;i<=NF;i++) if ($i ~ /^ *status *$/) sc=i; next }
      st=$sc; gsub(/\*\*|`/,"",st); gsub(/^ +| +$/,"",st); id=$2; gsub(/^ +| +$/,"",id)
      printf "  - %s: %s\n", id, substr(st,1,90) }' "$ov" | head -15
fi
# rotation (agents/prompts/rotation.md): a carry written in the last 24 h is the successor's first read (80-rotation-and-plan)
crole="${AGENT_ROLE:-${rf:-adjutant}}"; carry="$REPO/agents/state/carry/$crole.md"
# the attended role was `overlord` until 2026-10-25 (80-adjutant): a newer carry under the old name is still the one to read
old="$REPO/agents/state/carry/overlord.md"
if [ -z "${AGENT_ROLE:-}" ] && [ -z "${rf:-}" ] && [ -f "$old" ] && { [ ! -f "$carry" ] || [ "$old" -nt "$carry" ]; }; then carry="$old"; fi
if [ -f "$carry" ] && [ -n "$(find "$carry" -mmin -1440 2>/dev/null)" ]; then
  echo "Carry from the previous $crole session (agents/state/carry/$crole.md, first 40 lines — read it, then the wake view):"
  head -40 "$carry"
fi
dl="$REPO/agents/state/drift.log"
[ -f "$dl" ] && { c=$(grep -vc '^#' "$dl"); echo "Drift lines total: $c (last: $(grep -v '^#' "$dl" | tail -1 | cut -c1-120))"; }
exit 0
