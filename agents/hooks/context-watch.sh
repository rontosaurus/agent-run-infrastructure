#!/usr/bin/env bash
# UserPromptSubmit hook — H6: context-size notice for attended sessions (the owner's ask, 2026-09-30).
# Every turn re-reads the whole context from cache, and a turn after >1 h idle re-WRITES all of it
# (the 1 h cache TTL) — 61 % of usage in the 09-30 audit. This hook never blocks; it tells the owner
# (systemMessage) and the model (additionalContext) when a fresh session would be cheaper.
# Thresholds: context-watch.conf next to this file.
set -u
[ "${AGENT_ROLE:-interactive}" = interactive ] || exit 0   # headless overseers/workers have their own ceiling
here="$(cd "$(dirname "$0")" && pwd)"
WARN_AT=150000 ADJ_WARN_AT=250000 STEP=100000 IDLE_MIN=55 IDLE_CTX=60000
[ -f "$here/context-watch.conf" ] && . "$here/context-watch.conf"
in="$(cat)"
tp="$(printf '%s' "$in" | jq -r '.transcript_path // empty')"
sid="$(printf '%s' "$in" | jq -r '.session_id // empty')"
[ -n "$tp" ] && [ -f "$tp" ] && [ -n "$sid" ] || exit 0
# Select on parsed JSON, not field order (transcript lines put "message" before "type"): bound to the
# last 400 "usage" lines, then the newest main-chain assistant line that carries .message.usage.
last="$(tac "$tp" | grep -m400 '"usage"' | jq -c 'select(.type=="assistant" and .isSidechain!=true and (.message.usage|type)=="object")' 2>/dev/null | head -n1)"
[ -n "$last" ] || exit 0
ctx=$(printf '%s' "$last" | jq '.message.usage | (.input_tokens//0)+(.cache_read_input_tokens//0)+(.cache_creation_input_tokens//0)')
ts=$(printf '%s' "$last" | jq -r '.timestamp // empty')
idle=0; [ -n "$ts" ] && idle=$(( ( $(date +%s) - $(date -d "$ts" +%s 2>/dev/null || date +%s) ) / 60 ))
st="${CTXWATCH_STATE:-/home/agent/framework/agents/state/sessions}"
mkdir -p "$st"; f="$st/$sid.ctx"
# The adjutant's size notice starts at ADJ_WARN_AT and asks for the card (rotation.md "Adjutant card"). A prompt line could not hold this: 11-05 the 150k text won.
role="$(head -c 32 "${CTXWATCH_ROLES:-/home/agent/.local/state/infra-role-guard/roles}/$sid" 2>/dev/null | tr -cd 'a-z')"
adj=0; case "$role" in adjutant|overlord) adj=1; WARN_AT=$ADJ_WARN_AT; f="$f.adj";; esac   # own tier file: a live session may already hold tier 1 from the old 150k notice
tier=$(cat "$f" 2>/dev/null || echo 0)
k=$(( ctx / 1000 ))
msg=""
if [ "$idle" -ge "$IDLE_MIN" ] && [ "$ctx" -ge "$IDLE_CTX" ]; then
  msg="Context notice: this session was idle ${idle} min with ~${k}k tokens of context — this turn re-writes the whole cache. If the next step is a new topic, a fresh session is cheaper (state lives in the repo)."
elif [ "$ctx" -ge "$WARN_AT" ]; then
  now=$(( (ctx - WARN_AT) / STEP + 1 ))
  if [ "$now" -gt "$tier" ]; then
    echo "$now" > "$f"
    msg="Context notice: ~${k}k tokens — every turn now re-reads all of it."
    if [ "$adj" = 1 ]; then card=1; else msg="$msg Time to wrap up: close this session (✓) and continue in a fresh one."; fi
  fi
fi
[ -n "$msg" ] || exit 0
ask="Open your reply with this notice in one line, then propose a hand-off: what to record in the repo/state so a fresh session can continue."
[ "${card:-0}" = 1 ] && ask="Ask the Adjutant card now: agents/prompts/rotation.md, section Adjutant card."
jq -n --arg m "$msg" --arg a "$ask" '{systemMessage:$m, hookSpecificOutput:{hookEventName:"UserPromptSubmit",
  additionalContext:("[H6] " + $m + " " + $a)}}'
exit 0
