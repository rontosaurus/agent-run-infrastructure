#!/usr/bin/env bash
# role.sh — which role is the calling session? (80-coordinator-live §4 "The role must reach Bash"). Executable AND sourceable.
#   role.sh role   → coordinator|strategist|adjutant|overmind|<$AGENT_ROLE>|interactive
#   role.sh sid    → the caller's CLI session id (empty if it cannot be resolved)
# Sourced: agent_role, agent_sid. Order: walk the process tree to the first ancestor pid that
# agents/state/sessions/<sid>.json (written by session-start.sh) registers → sid → roles/<sid>; else star-COORD's 3rd field
# == sid → coordinator — coordinator/strategist there WIN over $AGENT_ROLE; else $AGENT_ROLE if non-empty; else the tree's adjutant/overmind; else interactive. Honours AGENTS_REPO. Never prints anything but the answer; never fails.
_role_repo() { printf '%s' "${AGENTS_REPO:-/home/agent/framework}"; }

_cli_sessions_dir() {   # the CLI's own live-session files; the override exists only under the test flag
  if [ "${AGENTS_TEST:-}" = 1 ] && [ -n "${CLAUDE_SESSIONS_DIR:-}" ]; then printf '%s' "$CLAUDE_SESSIONS_DIR"; else printf '%s' "$HOME/.claude/sessions"; fi
}

agent_sid() {   # live truth first: the CLI's ~/.claude/sessions/<pid>.json for the nearest ancestor; the H5 registry second (it can be stale after /clear)
  local reg p pids="" f s d
  reg="$(_role_repo)/agents/state/sessions"
  d="$(_cli_sessions_dir)"
  p=$$
  while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
    pids="$pids $p"
    p=$(awk '{print $4}' "/proc/$p/stat" 2>/dev/null)
  done
  for p in $pids; do
    s=$(jq -r '.sessionId // empty' "$d/$p.json" 2>/dev/null) || continue
    [ -n "$s" ] && { printf '%s' "$s"; return 0; }
  done
  for f in "$reg"/*.json; do
    [ -e "$f" ] || continue
    s=$(jq -r '[(.pid // 0), (.session_id // "")] | @tsv' "$f" 2>/dev/null) || continue
    p=${s%%$'\t'*}; s=${s#*$'\t'}
    case " $pids " in *" $p "*) [ -n "$s" ] && { printf '%s' "$s"; return 0; } ;; esac
  done
  return 0
}

_reg_in_coord_folder() {   # star-COORD's 3rd field counts only for a session registered from the coordinator role folder
  local f c
  for f in "$(_role_repo)"/agents/state/sessions/*.json; do
    [ -e "$f" ] || continue
    [ "$(jq -r '.session_id // empty' "$f" 2>/dev/null)" = "$1" ] || continue
    c=$(jq -r '.cwd // empty' "$f" 2>/dev/null)
    case "$c" in /home/agent/sessions/roles/coordinator|/home/agent/sessions/roles/coordinator/*) return 0 ;; esac
  done
  return 1
}

_reg_role_folder() {   # a session registered from ~/sessions/roles/<coordinator|strategist> IS that role, whatever its role file says (2026-10-26 #7)
  local f c
  for f in "$(_role_repo)"/agents/state/sessions/*.json; do
    [ -e "$f" ] || continue
    [ "$(jq -r '.session_id // empty' "$f" 2>/dev/null)" = "$1" ] || continue
    c=$(jq -r '.cwd // empty' "$f" 2>/dev/null)
    case "$c" in /home/agent/sessions/roles/coordinator|/home/agent/sessions/roles/coordinator/*) printf coordinator; return 0 ;;
                 /home/agent/sessions/roles/strategist|/home/agent/sessions/roles/strategist/*) printf strategist; return 0 ;; esac
  done
}

agent_role() {   # the registry wins for coordinator/strategist (an env prefix cannot unscope them); $AGENT_ROLE only when the tree resolves nothing scoped
  local sid r="" reg
  reg="$(_role_repo)/agents/state/sessions"
  sid="$(agent_sid)"
  if [ -n "$sid" ]; then
    r=$(_reg_role_folder "$sid"); [ -n "$r" ] && { printf '%s' "$r"; return 0; }
    r=$(head -c 40 "${ROLE_GUARD_STATE:-/home/agent/.local/state/infra-role-guard}/roles/$sid" 2>/dev/null | tr -d '[:space:]')
    case "$r" in coordinator|strategist|adjutant|overmind) ;; *) r="" ;; esac
    if [ -z "$r" ] && [ "$(head -n1 "$reg/star-COORD" 2>/dev/null | cut -f3)" = "$sid" ] && _reg_in_coord_folder "$sid"; then r=coordinator; fi
  fi
  case "$r" in coordinator|strategist) printf '%s' "$r"; return 0 ;; esac
  if [ -n "${AGENT_ROLE:-}" ]; then printf '%s' "$AGENT_ROLE"; return 0; fi
  [ -n "$r" ] && { printf '%s' "$r"; return 0; }
  printf 'interactive'
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  case "${1:-role}" in
    role) agent_role; echo ;;
    sid)  agent_sid; echo ;;
    *)    echo "usage: role.sh role|sid" >&2; exit 2 ;;
  esac
fi
