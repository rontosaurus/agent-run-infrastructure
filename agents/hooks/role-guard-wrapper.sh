#!/usr/bin/env bash
# role-guard-wrapper.sh — what ~/.claude/settings.json calls (installed beside role-guard.py by agents/bin/install). A missing hook file
# must not lock node1 (review 2026-10-25 #7): say so on stderr and allow — EXCEPT for a session whose cwd is a role folder
# (~/sessions/roles/…) or whose role file is coordinator/strategist (ticket-claimed): that one is DENIED, since an unguarded coordinator/strategist is the thing the guard exists to stop (2026-10-26 #7).
# Test override: ROLE_GUARD_FILE.
F=${ROLE_GUARD_FILE:-/home/agent/.claude/hooks/role-guard.py}; [ -f "$F" ] && exec /usr/bin/python3 -I "$F"   # -I: no ~/.local site-packages / .pth / PYTHON* env (read 12 #5); absolute path: no PATH shadow (read 13 #3)
in=$(cat)
echo "[role-guard] not installed: $F" >&2
# a ticket-claimed (role-ticket) coordinator/strategist has no role-folder cwd, but its role file says what it is: fail closed for it too
RS=/home/agent/.local/state/infra-role-guard; [ "${AGENTS_TEST:-}" = 1 ] && RS="${ROLE_GUARD_STATE:-$RS}"
sid=$(printf '%s' "$in" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9._-]*\)".*/\1/p' | head -n1)
rolefile=""; [ -n "$sid" ] && [ -r "$RS/roles/$sid" ] && case "$(head -c 40 "$RS/roles/$sid" 2>/dev/null | tr -d '[:space:]')" in coordinator|strategist) rolefile=1 ;; esac
if [ -n "$rolefile" ] || printf '%s' "$in" | grep -Eq '"cwd"[[:space:]]*:[[:space:]]*"/home/agent/sessions/roles(/|")'; then
  why="[role-guard] not installed ($F) and this session is a coordinator/strategist (role folder or claimed role): denied (run agents/bin/install)"
  if printf '%s' "$in" | grep -Eq '"hook_event_name"[[:space:]]*:[[:space:]]*"UserPromptSubmit"'; then
    printf '{"decision": "block", "reason": "%s"}\n' "$why"
  else
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "%s"}}\n' "$why"
  fi
fi
exit 0
