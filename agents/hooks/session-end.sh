#!/usr/bin/env bash
set -u
REG=/home/agent/framework/agents/state/sessions
sid="$(jq -r '.session_id // empty' 2>/dev/null)"
[ -n "$sid" ] && rm -f "$REG/$sid.json" "$REG/$sid.ctx"   # .ctx = H6 notice tier
exit 0
