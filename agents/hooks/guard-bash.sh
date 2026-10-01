#!/usr/bin/env bash
# PreToolUse hook (matcher: Bash) — class-H gates H1, H2, H4 from agents/ROUTING.md.
# stdin: hook JSON; exit 2 + stderr = block (the message reaches the model). Exit 0 = allow.
set -u
REPO=/home/agent/framework
DRIFT="$REPO/agents/bin/drift"
cmd="$(jq -r '.tool_input.command // empty' 2>/dev/null)"
[ -z "$cmd" ] && exit 0
role="${AGENT_ROLE:-interactive}"
init="${AGENT_INITIATIVE:--}"

block() { # $1 gate, $2 reason
  printf 'BLOCKED by gate %s: %s\n' "$1" "$2" >&2
  [ "${AGENT_EVAL:-0}" = 1 ] && exit 2   # eval runs (agents/bin/eval) never write drift lines
  [ -x "$DRIFT" ] && "$DRIFT" "hook-block:$1" "$init" "$role: [$(printf '%s' "$2" | head -c 90 | tr '\n' ' ')] $(printf '%s' "$cmd" | head -c 160 | tr '\n' ' ')" >/dev/null 2>&1
  exit 2
}

# H1 — nothing to anyone but the owner (the no-sends rule)
if printf '%s' "$cmd" | grep -Eq 'notify[./]notify\b|second_phone'; then
  block H1 "notify.notify broadcasts to every device and mobile_app_second_phone is a household member phone. Only notify.mobile_app_owner_phone (the owner) or persistent_notification.create are allowed, and only when the task calls for it."
fi

# H2 — bws discipline (CLAUDE.md rule 2 / D19)
if printf '%s' "$cmd" | grep -Eq '\bbws\b'; then
  if printf '%s' "$cmd" | grep -Eq 'bws +secret +list' && ! printf '%s' "$cmd" | grep -q 'jq'; then
    block H2 "bare 'bws secret list' prints secret VALUES. Project it: bws secret list … | jq -r '.[] | [.key,.id] | @tsv'"
  fi
  if printf '%s' "$cmd" | grep -Eq 'bws +(secret +(create|edit|delete)|project|access-token|run\b)'; then
    block H2 "node1's bws account is read-only on project node1; write/admin subcommands are not for this box."
  fi
  # a redirect after the fetch leaks the value — but `2>` (stderr) and `2>&1` are fine; `>`, `>&`, `1>`, `&>` are not (narrowed 2026-09-30, 3 fp on 09-27)
  if printf '%s' "$cmd" | grep -Eq 'bws +secret +get[^|]*(\| *(cat|tee|echo)|(^|[^0-9&])>|1>|&>)'; then
    block H2 "never print or redirect a secret value; capture it into a shell variable in-process."
  fi
fi

# H4 — unattended runs may not perform A2 (irreversible) actions
# Narrowed 2026-09-30 (overmind review 4: 7 of 8 blocks that day were false positives, 0 true):
# power words match only in COMMAND POSITION (line start, after ; & | ( ` $( or an opening quote,
# through sudo/env/nohup/exec), never inside a word (shutdown-runbook.md, srv.shutdown(), reboot-pending)
# or mid-prose; the rm and git matches stop at the next ; & |; `git -C <dir>` is seen through.
if [ "$role" != "interactive" ]; then
  a2=""
  q="'"
  cpos='(^|[;&|(`"'"$q"']|\$\()[[:space:]]*((sudo|nohup|exec|env|command)( +-[^ ]+)* +)*'
  wend='([[:space:];&|)`"'"$q"']|$)'
  g='git( +-[cC] +[^ ;&|]+)*'
  printf '%s' "$cmd" | grep -Eq 'kubectl +(delete|drain|cordon)\b' && ! printf '%s' "$cmd" | grep -Eq 'kubectl +delete +(pod|pods|po|job|jobs)\b' && a2="kubectl delete of a non-pod resource"
  printf '%s' "$cmd" | grep -Eq 'helm +(uninstall|delete)\b' && a2="helm uninstall"
  printf '%s' "$cmd" | grep -Eq '\brm +(-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b[^;&|]*(/mnt|/opt|/var|/etc|/srv|~|\$HOME)' && a2="recursive rm on a live path"
  printf '%s' "$cmd" | grep -Eq "$g"' +push\b' && a2="git push (the overlord pushes after gates)"
  printf '%s' "$cmd" | grep -Eq "$g"' +(merge|rebase)[[:space:]][^;&|]*\bmain\b|'"$g"' +(switch|checkout) +main\b' && a2="touching main (work stays on init/<id>)"
  { printf '%s' "$cmd" | grep -Eq "$cpos"'(reboot|shutdown|poweroff|halt)'"$wend" \
    || printf '%s' "$cmd" | grep -Eq '\bssh\b[^;&|]*[[:space:]"'"$q"'](sudo +)?(reboot|shutdown|poweroff|halt)'"$wend" \
    || printf '%s' "$cmd" | grep -Eq 'systemctl +((stop|disable|restart|mask) +k3s|reboot|poweroff|halt|kexec)\b' \
    || printf '%s' "$cmd" | grep -Eq '\bipmitool\b[^;&|]*\bpower +(off|cycle|reset|soft)\b'; } && a2="host reboot / power-off / k3s stop"
  printf '%s' "$cmd" | grep -Eq 'kubectl +apply\b.*k8s/(tls|tunnel-agent|pocket-id)\b' && a2="apply under k8s/tls|tunnel-agent|pocket-id (edge/identity)"
  printf '%s' "$cmd" | grep -Eq '(api\.cloudflare\.com|porkbun\.com|api\.ui\.com|unifi|/api/firewall/|192\.0\.2\.1[:/]|192\.0\.2\.1$)' && printf '%s' "$cmd" | grep -Eq -- '-X *(POST|PUT|PATCH|DELETE)|--data|-d ' && a2="write call to a DNS/tunnel/network provider API"
  printf '%s' "$cmd" | grep -Eq '\b(mdadm|parted|mkfs(\.[a-z0-9]+)?|wipefs|sgdisk|fdisk|lvremove|vgremove|pvremove)\b' && a2="storage layout tool"
  printf '%s' "$cmd" | grep -Eq 'notify[./]mobile_app_' && printf '%s' "$cmd" | grep -Eq '\b(curl|wget|hass-cli|websocat)\b|/api/services/|call_service|'"$cpos"'ha +[a-z]' && a2="a phone push (unattended runs use persistent_notification.create and the Ask the owner queue)"
  printf '%s' "$cmd" | grep -Eq 'ha\.infra.example|8123' && printf '%s' "$cmd" | grep -Eq 'services/notify|/api/services/[a-z_]+/(send|delete|remove)' && a2="HA send/delete service call"
  [ -n "$a2" ] && block H4 "unattended run ($role, $init) attempted an A2 action: $a2. Stage it and list it under 'Needs the owner' instead."
fi
exit 0
