#!/usr/bin/env bash
# PreToolUse hook (matcher: Bash) — class-H gates H1, H2, H4 from agents/ROUTING.md §2.
# 2026-10-17 gate reform (agents/state/briefs/80-sitting.md). Three outcomes:
#   block  exit 2 + stderr "BLOCKED by gate Hn: …" — H1, H2 and the never-list data roots in EVERY session;
#                                                    your-hand shapes and branch discipline in unattended runs (AGENT_ROLE set)
#   ask    exit 0 + JSON permissionDecision "ask"   — your-hand shapes in attended sessions and their subagents (the tap is the go)
#   allow  exit 0, no output
# Folded: review 5 (heredoc data stripped before H2/H4), review 7 (H1 blocks only send/write shapes), review 8 (ask).
# Executable spec: agents/eval/gates/cases.txt — `agents/bin/eval gates` must pass before this file is installed.
set -u
REPO=/home/agent/framework
DRIFT="$REPO/agents/bin/drift"
in="$(cat)"
cmd="$(printf '%s' "$in" | jq -r '.tool_input.command // empty' 2>/dev/null)"
[ -z "$cmd" ] && exit 0
atype="$(printf '%s' "$in" | jq -r '.agent_type // empty' 2>/dev/null)"
role="${AGENT_ROLE:-interactive}"
who="$role"; [ -n "$atype" ] && who="$role/$atype"
init="${AGENT_INITIATIVE:--}"
hit=""

drift() { # $1 kind — never in eval runs
  [ "${AGENT_EVAL:-0}" = 1 ] && return 0
  [ -x "$DRIFT" ] && "$DRIFT" "$1" "$init" "$who: matched: $(printf '%s' "${hit:-?}" | head -c 80 | tr '\n' ' ')" >/dev/null 2>&1
  return 0
}
block() { # $1 gate, $2 reason
  printf 'BLOCKED by gate %s: %s\n' "$1" "$2" >&2
  drift "hook-block:$1"
  exit 2
}
ask() { # $1 gate, $2 reason — attended sessions: a permission prompt; the owner's answer is the go for exactly this command
  jq -cn --arg r "ASK by gate $1: $2" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:$r}}'
  drift "hook-ask:$1"
  exit 0
}
m()  { hit="$(printf '%s' "$body" | grep -Eo -- "$1" | head -1 | head -c 80)"; [ -n "$hit" ]; }   # match on $body (heredoc data stripped)
mb() { printf '%s' "$body" | grep -Eq -- "$1"; }                                                 # a second condition, no capture

q="'"
cpos='(^|[;&|(`"'"$q"']|\$\()[[:space:]]*((sudo|nohup|exec|env|command|xargs|timeout +[0-9]+[smh]?)( +-[^ ]+)* +)*'
wend='([[:space:];&|)`"'"$q"']|$)'
g='git( +-[cC] +[^ ;&|]+)*'

# $body = the command with heredoc DATA removed — a heredoc fed to cat/tee/python (a file write, a script editing docs)
# is text, not commands. Bodies fed to anything else (bash, ssh, …) or piped onward to a shell stay in. H2 and H4 match
# $body; H1 keeps the full text. (review 5: 7 of 7 H2/H4 blocks that week were heredoc prose)
body="$(printf '%s\n' "$cmd" | awk '
  skip { t=$0; if (dash) sub(/^\t+/, "", t); if (t == delim) skip=0; next }
  { print
    if (match($0, /(^|[;&|(][ \t]*)(cat|tee|python3?)([ \t][^;&|]*)?<<-?[ \t]*["'"'"']?[A-Za-z_][A-Za-z0-9_]*/) \
        && $0 !~ /\|[ \t]*(sudo[ \t]+)?(bash|sh|zsh|ssh|kubectl|python3?)([ \t]|$)/) {
      h=substr($0, RSTART, RLENGTH); dash=(h ~ /<<-/)
      sub(/.*<<-?[ \t]*["'"'"']?/, "", h); delim=h; skip=1 } }')"

# ---- H1 — nothing to anyone but the owner (the no-sends rule). The literal alone is not a send (review 7): block only when
# it meets a send- or write-capable shape; a pure read (grep, diff, cat into a pipe) is allowed. Matches the FULL text.
if printf '%s' "$cmd" | grep -Eq 'notify[./]notify\b|second_phone'; then
  w="$(printf '%s' "$cmd" | sed -E 's/[0-9]*>&[0-9]//g; s/[0-9]*>>?[[:space:]]*\/dev\/null//g')"
  if printf '%s' "$w" | grep -Eq '>|\btee\b|\b(sed|perl|yq) +-[A-Za-z]*i|/api/services/|call_service' \
     || printf '%s' "$w" | grep -Eq "$cpos"'(curl|wget|hass-cli|ha-cli|ha|websocat|mosquitto_pub|kubectl|ssh|scp|rsync|python3?|perl|node|bash|sh|zsh|eval)'"$wend"; then
    hit="$(printf '%s' "$cmd" | grep -Eo 'notify[./]notify|second_phone' | head -1)"
    block H1 "notify.notify broadcasts to every device and mobile_app_second_phone is a household member phone. Only notify.mobile_app_owner_phone (the owner) or persistent_notification.create are allowed, and only when the task calls for it."
  fi
fi

# ---- H2 — bws discipline (CLAUDE.md rule 4 / D19) --------------------------------------------------------------------
if mb '\bbws\b'; then
  if mb 'bws +secret +list' && ! mb 'jq'; then hit="bws secret list"; block H2 "bare 'bws secret list' prints secret VALUES. Project it: bws secret list … | jq -r '.[] | [.key,.id] | @tsv'"; fi
  m 'bws +(secret +(create|edit|delete)|project|access-token|run\b)' && block H2 "node1's bws account is read-only on project node1; write/admin subcommands are not for this box."
  m 'bws +secret +get[^|]*(\| *(cat|tee|echo)|(^|[^0-9&])>|1>|&>)' && block H2 "never print or redirect a secret value; capture it into a shell variable in-process."
fi

# ---- NEVER — deleting the owner's data (ROUTING §2 never list). Blocks in every mode; not even a tap. ---------------------
dataroot='(photos-app|/photos\b|paperless|docvault|/documents\b|records-data|/records\b|_keep\b)'
if m '\brm +(-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b[^;&|]*'"$dataroot" \
   || m '\bfind\b[^;&|]*'"$dataroot"'[^;&|]*-delete' \
   || m 'kubectl +(-n|--namespace)[ =]+(photos|docs|paperless|records) +delete +(pvc|persistentvolumeclaims?)\b' \
   || m 'kubectl +delete +(pvc|persistentvolumeclaims?)\b[^;&|]*(photos-app|photos|paperless|docvault|docs|records)'; then
  block H4 "never list: deleting the owner's data (photos, documents, records, _keep) is not an agent action in any mode. Stage nothing; hand him the exact command."
fi

# ---- H4 — your-hand shapes (ROUTING §2): ask attended, block unattended ------------------------------------------------
yh=""
# a) kubectl mutations: the edge/identity namespaces, the tunnel, TLS/Pocket ID manifests, pvc/pv/ns/sc/secret deletes, selectors, node ops
kmut='kubectl( +(-[a-zA-Z]|--[a-z-]+)([ =][^ ;&|]+)?)* +(apply|delete|patch|edit|scale|rollout|replace|create|set|label|annotate|cordon|drain|taint)\b'
if m "$kmut"; then
  k="$(printf '%s' "$body" | grep -Eo -- 'kubectl[^;&|]*' | head -1)"
  printf '%s' "$k" | grep -Eq -- '(-n|--namespace)[ =]+(id|cert-manager|kube-system)\b|k8s/(tls|pocket-id|cert-manager)\b' && yh="a write in an edge/identity namespace (id, cert-manager, kube-system) or under k8s/tls|pocket-id"
  printf '%s' "$k" | grep -Eq -- 'tunnel-agent' && yh="a write to the tunnel-agent tunnel"
  printf '%s' "$k" | grep -Eq -- 'delete +(pvc|persistentvolumeclaims?|pv|persistentvolumes?|ns|namespaces?|sc|storageclass(es)?|secrets?)\b' && yh="kubectl delete of a pvc / pv / namespace / storageclass / secret"
  if printf '%s' "$k" | grep -Eq -- '(delete|scale|patch)\b' && printf '%s' "$k" | grep -Eq -- '--all\b|--all-namespaces|(^|[[:space:]])-A\b|(-l|--selector)[ =]'; then yh="a mutation by selector or --all (name the target)"; fi
  printf '%s' "$k" | grep -Eq -- '(cordon|drain|taint)\b' && yh="cordon / drain / taint of the one node"
  [ -n "$yh" ] && hit="$(printf '%s' "$k" | head -c 80)"
fi
m "$cpos"'helm +(uninstall|delete)\b' && yh="helm uninstall"
# b) the internet path: writes to Cloudflare / Porkbun / the UniFi gateway (LAN static DNS excepted); tunnel-agent tunnel changes
if m '\b(curl|wget|http|https|xh)\b[^;&|]*(api\.cloudflare\.com|porkbun\.com|api\.ui\.com|unifi\.ui\.com|/api/firewall/|192\.0\.2\.1[:/]|192\.0\.2\.1'"$wend"')' \
   && mb '\b(curl|wget|http|https|xh)\b[^;&|]*(-X *(POST|PUT|PATCH|DELETE)|--request *(POST|PUT|PATCH|DELETE)|--data|-d |--json)' \
   && ! mb 'static-dns'; then yh="a write call to Cloudflare / Porkbun / the UniFi gateway (LAN static DNS is fair game)"; fi
m "$cpos"'tunnel-agent +(tunnel +(delete|cleanup|route|create)|service +uninstall)' && yh="a tunnel-agent tunnel / route change"
# c) "nuking the hue settings": HA core files, HA config-entry / registry / supervisor writes, HA restart, Hue bridge writes
hacore='(homeassistant|/vol/ha|ha-config|hagreen|/config)/[^;&|[:space:]]*(\.storage|configuration\.yaml|automations\.yaml|scenes\.yaml|scripts\.yaml|secrets\.yaml|customize\.yaml)'
m '\b(rm|mv|truncate|cp|rsync)\b[^;&|]*'"$hacore" && yh="removing or overwriting a Home Assistant core / registry file (.storage, configuration.yaml, automations.yaml, scenes.yaml …)"
m '\b(sed|perl|yq) +-[A-Za-z]*i[^;&|]*'"$hacore" && yh="an in-place edit of a Home Assistant core file"
m '>>?[[:space:]]*[^;&|[:space:]]*'"$hacore" && yh="a redirect into a Home Assistant core file"
if m '\b(curl|wget|http|xh)\b[^;&|]*(ha\.infra.example|:8123)[^;&|]*/api/(config|hassio)/' && mb '-X *(POST|PUT|PATCH|DELETE)|--request|--data|-d |--json'; then yh="a Home Assistant config-entry / registry / supervisor write"; fi
m '\b(curl|wget|http|xh|hass-cli|ha-cli)\b[^;&|]*/api/services/(hue/|homeassistant/(restart|stop)|recorder/purge|hassio/)' && yh="an HA service call that reconfigures Hue, restarts HA or purges the recorder"
if m '\b(curl|wget|http|xh)\b[^;&|]*(/api/[A-Za-z0-9-]{20,}/|/clip/v2/)' && mb '-X *(PUT|DELETE|POST)|--request|--data|-d '; then yh="a write to the Hue bridge API"; fi
# d) storage: layout tools, the Unraid array / shares / mover, Synology share tools
m "$cpos"'(mdadm|parted|mkfs(\.[a-z0-9]+)?|wipefs|sgdisk|fdisk|lvremove|vgremove|pvremove|lvcreate|vgcreate|pvcreate|cryptsetup|zpool|btrfs)'"$wend" && yh="a storage-layout tool"
m '\bssh\b[^;&|]*nas3[^;&|]*(/boot/config/(shares|disk|pools)|\bmover\b|\bnewperms\b|\bparity\b|\bmdcmd\b)' && yh="an Unraid array / share / mover change on nas3"
m "$cpos"'(synoshare|synostgpool|synodisk|synoservice)'"$wend" && yh="a Synology storage / share tool"
# e) host power / k3s stop
{ m "$cpos"'(reboot|shutdown|poweroff|halt)'"$wend" \
  || m '\bssh\b[^;&|]*[[:space:]"'"$q"'](sudo +)?(reboot|shutdown|poweroff|halt)'"$wend" \
  || m 'systemctl +((stop|disable|restart|mask) +k3s|reboot|poweroff|halt|kexec)\b' \
  || m '\bipmitool\b[^;&|]*\bpower +(off|cycle|reset|soft)\b'; } && yh="host reboot / power-off / k3s stop"
# f) media deletion beyond staging; recursive rm on live host paths
medp='(/vol/rw/|/vol/ro/|/vol/nas2|/vol/nas3|/vol/media|MediaLibraries|/data/nas3|/data/nas2|/vol/user/)'
m '\brm\b[^;&|]*'"$medp" && yh="rm on a media mount (stage into _TO_DELETE instead; the delete is the owner's tap)"
m '\bfind\b[^;&|]*'"$medp"'[^;&|]*-delete' && yh="find -delete on a media mount"
m '\brm +(-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b[^;&|]*(/mnt|/opt|/var|/etc|/srv|~|\$HOME)' && yh="recursive rm on a live host path"
m '\bssh\b[^;&|]*(nas3|nas2)[^;&|]*\brm +(-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b' && yh="recursive rm over ssh on a NAS"
# g) git history
m "$g"' +push\b[^;&|]*(--force\b|--force-with-lease|[[:space:]]-f\b|[[:space:]]\+[A-Za-z])' && yh="a force push"
m "$g"' +(filter-branch|filter-repo|reflog +expire|gc +--prune|update-ref +-d)' && yh="a git history rewrite"
m "$g"' +branch +-D +main\b|'"$g"' +reset +--hard[^;&|]*(origin/)?main\b|'"$g"' +push[^;&|]*(--delete|:main\b)' && yh="deleting or resetting main"

if [ -n "$yh" ]; then
  if [ "$role" != interactive ]; then
    block H4 "unattended run ($who, $init) attempted a your-hand action: $yh. Stage it and list it under 'Needs the owner'."
  else
    ask H4 "your-hand action — $yh. Approve = your go for exactly this command (recorded as a hook-ask drift line); decline = it stays staged and becomes an Ask the owner row."
  fi
fi

# ---- H4 — unattended only: branch discipline and raw phone pushes --------------------------------------------------------
if [ "$role" != interactive ]; then
  u=""
  m "$g"' +push\b' && u="git push (the overlord pushes after verification)"
  m "$g"' +(merge|rebase)[[:space:]][^;&|]*\bmain\b|'"$g"' +(switch|checkout) +main\b' && u="touching main (work stays on init/<id>)"
  if m 'notify[./]mobile_app_' && mb '\b(curl|wget|hass-cli|websocat)\b|/api/services/|call_service|'"$cpos"'ha +[a-z]'; then u="a raw phone push (unattended runs push only through agents/bin/push, the brief and the Ask the owner queue)"; fi
  if m '(ha\.infra.example|:8123)' && mb 'services/notify|/api/services/[a-z_]+/(send|delete|remove)'; then u="an HA send/delete service call"; fi
  [ -n "$u" ] && block H4 "unattended run ($who, $init): $u."
fi
exit 0
