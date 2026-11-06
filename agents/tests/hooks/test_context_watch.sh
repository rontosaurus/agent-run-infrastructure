#!/usr/bin/env bash
# H6 context-watch: current transcript field order (message before type), sidechain line newest.
set -u
root="$(cd "$(dirname "$0")/../../.." && pwd)"; hook="$root/agents/hooks/context-watch.sh"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT; fail=0
line() { # ctx sidechain
  printf '{"parentUuid":"x","isSidechain":%s,"message":{"model":"m","usage":{"input_tokens":1,"cache_read_input_tokens":%s,"cache_creation_input_tokens":0}},"type":"assistant","timestamp":"%s"}\n' "$2" "$1" "$(date -u +%FT%TZ)"; }
run() { printf '{"transcript_path":"%s","session_id":"%s"}' "$t/$1.jsonl" "$1" | AGENT_ROLE=interactive CTXWATCH_STATE="$t/st" CTXWATCH_ROLES="$t/roles" bash "$hook"; }
chk() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (got '$2' want '$3')"; fail=1; fi; }
{ line 200000 false; line 5000 true; } > "$t/hi.jsonl"     # main 200k, newest line a sidechain
{ line 40000 false; line 190000 true; } > "$t/lo.jsonl"    # main 40k, sidechain big and newest
out="$(run hi)"; chk "notice at 200k" "$(printf '%s' "$out" | jq -r '.systemMessage' | cut -c1-28)" "Context notice: ~200k tokens"
chk "tier file written" "$(cat "$t/st/hi.ctx" 2>/dev/null)" "1"
out="$(run hi)"; chk "no repeat at same tier" "$out" ""
out="$(run lo)"; chk "silent at 40k (sidechain ignored)" "$out" ""
chk "no tier file below threshold" "$(ls "$t/st/lo.ctx" 2>/dev/null)" ""
# the adjutant: silent below 250k, then the card; a tier held from the old 150k notice does not swallow it
mkdir -p "$t/roles" "$t/st"; for r in a154 a260 a360; do echo adjutant > "$t/roles/$r"; done; echo overmind > "$t/roles/m154"
line 154000 false > "$t/a154.jsonl"; line 260000 false > "$t/a260.jsonl"; line 154000 false > "$t/m154.jsonl"; line 360000 false > "$t/a360.jsonl"
out="$(run a154)"; chk "adjutant silent at 154k" "$out" ""
echo 1 > "$t/st/a260.ctx"; out="$(run a260)"
chk "adjutant card at 260k" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext' | grep -c 'Ask the Adjutant card')" "1"
chk "adjutant not told to wrap up" "$(printf '%s' "$out" | grep -c 'wrap up')" "0"
chk "adjutant keeps the card's trigger text" "$(printf '%s' "$out" | jq -r '.systemMessage' | grep -c 'tokens — every turn now re-reads')" "1"
out="$(run a260)"; chk "adjutant no repeat at same tier" "$out" ""
out="$(run a360)"; chk "adjutant card at 360k" "$(printf '%s' "$out" | grep -c 'Ask the Adjutant card')" "1"
out="$(run m154)"; chk "overmind still told at 154k" "$(printf '%s' "$out" | jq -r '.systemMessage' | grep -c 'wrap up')" "1"
exit $fail
