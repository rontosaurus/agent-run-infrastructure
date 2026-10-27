#!/usr/bin/env bash
# PreToolUse hook (matcher: Bash) — class-H gates H1, H2, H4 from agents/ROUTING.md §2.
# 2026-10-17 gate reform (agents/state/briefs/80-sitting.md). Three outcomes:
#   block  exit 2 + stderr "BLOCKED by gate Hn: …" — H1, H2 and the never-list data roots in EVERY session;
#                                                    your-hand shapes and branch discipline in unattended runs (AGENT_ROLE set)
#   ask    exit 0 + JSON permissionDecision "ask"   — your-hand shapes in attended sessions and their subagents (the tap is the go)
#   allow  exit 0, no output
# Folded: review 5 (heredoc data stripped before H2 and the attended ask; gate-fix 10-22: never before a block), review 7 (H1 blocks only send/write shapes), review 8 (ask).
# Executable spec: agents/eval/gates/cases.txt — `agents/bin/eval gates` must pass before this file is installed.
set -u
REPO=/home/agent/framework
DRIFT="$REPO/agents/bin/drift"
in="$(cat)"
cmd="$(printf '%s' "$in" | jq -r '.tool_input.command // empty' 2>/dev/null)"
[ -z "$cmd" ] && exit 0
# The regexes are line-based, so `rm -rf \⏎ /photos/x` must also be seen joined. But bash does not continue a comment or
# a quoted heredoc body, so the join alone can hide a line (`# note \⏎ sudo reboot`). Full-text checks read BOTH: $cmd
# becomes raw + joined (gate-fix 2026-10-22). The heredoc stripper reads $raw only.
raw="$cmd"
joined="$(printf '%s' "$raw" | sed -E ':a;/(^|[^\\])(\\\\)*\\$/{N;s/\\\n//;ba}')"
[ "$joined" != "$raw" ] && cmd="$raw"$'\n'"$joined"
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
t=""   # the text m/mb match — set per section: $body (heredoc data stripped) or the full $cmd
# m keeps $hit on a miss: the next m in a chain must not blank the match that set yh/u (drift lines read "matched: ?" 89/102, overmind 2026-10-25)
m()  { local h; h="$(printf '%s' "$t" | grep -Eo -- "$1" | head -1 | head -c 80)"; [ -n "$h" ] && hit="$h"; [ -n "$h" ]; }
mb() { printf '%s' "$t" | grep -Eq -- "$1"; }                                                    # a second condition, no capture

q="'"
bp='((/usr)?(/local)?/s?bin/)?'   # a path prefix: /sbin/reboot, /usr/bin/sudo
sopt=' +(-[A-Za-z] +[^- ][^ ]*|-[^ ]+|[A-Za-z_][A-Za-z0-9_]*=[^ ]*)'   # a prefix word's options: sudo -u root, env X=1
cpos='(^|[;&|(`"'"$q"']|\$\()[[:space:]]*('"$bp"'(sudo|doas|nohup|exec|env|command|builtin|xargs|nice|ionice|setsid|stdbuf|time|timeout('"$sopt"')* +[0-9.]+[smhd]?)('"$sopt"')* +)*'"$bp"
wend='([[:space:];&|)`"'"$q"']|$)'
g='git( +-[cC] +[^ ;&|]+)*'
rf='[[:space:]](-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)([[:space:]]|$)'
rmw='(^|[^-[:alnum:]_])rm\b'   # not --rm, not rmdir
rmr() { m "$rmw"'[^;&|]*('"$rf"'[^;&|]*'"$1"'|'"$1"'[^;&|]*'"$rf"')' || { mb "$1" && m '\bxargs\b[^;&|]*'"$rmw"'[^;&|]*'"$rf"; }; }   # rm -r with $1, either order
fdel() { m '\bfind\b[^;&|]*'"$1"'[^;&|]*-(delete|(exec|ok)(dir)?[^;&|]*'"$rmw"'[[:space:]])'; }                           # find PATH -delete / -exec|-ok rm

# $body = the command with heredoc DATA removed — a file write by heredoc is text, not commands (review 5: 7 of 7 H2/H4
# blocks that week were heredoc prose). 2026-10-22 gate-fix (Hatchery port security review + security persona): an
# ALLOWLIST, not a lexer. Data is stripped only when the whole command is one opener line
#   cat|tee [-a] [FILE] [>|>> FILE] <<[-]DELIM [>|>> FILE]      (plain FILE words: no quotes, $, `, ;&|<>()\)
# followed by its body and the exact delimiter line, and nothing else but blank / comment lines. An unquoted DELIM's body may not
# contain $( or a backtick (bash runs them). Anything else — a second command line, python, a pipe, an unterminated
# heredoc — is judged on the full text. $body serves only the attended ask and attended H2; every block matches $cmd.
# It reads $raw: a quoted body is literal (no join), and an unquoted body line ending in a backslash bails (bash joins it).
body="$(printf '%s\n' "$raw" | awk -v q="$q" '
  function bail() { bad=1; exit }
  BEGIN { w="[A-Za-z_][A-Za-z0-9_]*"; f="[A-Za-z0-9_./~+=:@%,-]+"
          op="^[ \t]*(cat|tee)([ \t]+(-a|--append|>>?[ \t]*" f "|" f "))*[ \t]*<<-?[ \t]*(" w "|\"" w "\"|" q w q "|\\\\" w ")([ \t]*>>?[ \t]*" f ")?[ \t]*$" }
  hd  { t=$0; if (hdash) sub(/^\t+/, "", t)
        if (t == hdelim) { hd=0; done=1; next }
        if (!hq && ($0 ~ /`|\$\(/ || $0 ~ /(^|[^\\])(\\\\)*\\$/)) bail()
        next }
  /^[ \t]*(#.*)?$/ { print; next }                      # blank and whole-line comments (bash continues neither)
  { if (done || lines++) bail()                         # one command line, nothing after the body
    print
    if ($0 ~ /<</ && $0 ~ op) {
      r=$0; sub(/^[^<]*<</, "", r); hdash=(r ~ /^-/); sub(/^-?[ \t]*/, "", r)
      match(r, "^(" w "|\"" w "\"|" q w q "|\\\\" w ")"); hdelim=substr(r, 1, RLENGTH)
      hq=(hdelim !~ ("^" w "$")); gsub(/["\\]/, "", hdelim); gsub(q, "", hdelim); hd=1 } }
  END { if (bad || hd) exit 3 }')" || body="$cmd"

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
t="$body"; [ "$role" != interactive ] && t="$cmd"
if mb '\bbws\b'; then
  if mb 'bws +secret +list' && ! mb 'jq'; then hit="bws secret list"; block H2 "bare 'bws secret list' prints secret VALUES. Project it: bws secret list … | jq -r '.[] | [.key,.id] | @tsv'"; fi
  m 'bws +(secret +(create|edit|delete)|project|access-token|run\b)' && block H2 "node1's bws account is read-only on project node1; write/admin subcommands are not for this box."
  m 'bws +secret +get[^|]*(\| *(cat|tee|echo)|(^|[^0-9&])>|1>|&>)' && block H2 "never print or redirect a secret value; capture it into a shell variable in-process."
fi
# a fetch inside an unquoted heredoc body runs while the text is written: the VALUE lands in the file (full text, every mode)
if printf '%s\n' "$raw" | awk '
     o { t=$0; if (dash) sub(/^\t+/, "", t); if (t == d) o=0; else if ($0 ~ /(\$\(|`)[^)`]*bws[ \t]+secret[ \t]+get/) f=1; next }
     match($0, /(^|[^<])<<-?[ \t]*[A-Za-z_][A-Za-z0-9_]*/) { d=substr($0, RSTART, RLENGTH); dash=(d ~ /<<-/); sub(/^[^<]*<<-?[ \t]*/, "", d); o=1 }
     END { exit !f }'; then
  hit="bws secret get in an unquoted heredoc body"; block H2 "bws secret get inside an unquoted heredoc expands into the written text — the value lands in the file. Fetch it at run time instead."
fi

# ---- NEVER — deleting the owner's data (ROUTING §2 never list). Blocks in every mode; not even a tap. Full text. ----------
t="$cmd"
dataroot='(photos-app|/photos\b|paperless|docvault|/documents\b|records-data|/records\b|_keep\b)'
if rmr "$dataroot" \
   || fdel "$dataroot" \
   || m '\brsync\b[^;&|]*(--(del(ete[a-z-]*)?|remove-source-files)\b[^;&|]*'"$dataroot"'|'"$dataroot"'[^;&|]*--(del(ete[a-z-]*)?|remove-source-files)\b)' \
   || m '(^|[^-[:alnum:]_])(unlink|shred)\b[^;&|]*'"$dataroot" \
   || m 'kubectl +(-n|--namespace)[ =]+(photos|docs|paperless|records) +delete +(pvc|persistentvolumeclaims?)\b' \
   || m 'kubectl +delete +(pvc|persistentvolumeclaims?)\b[^;&|]*(photos-app|photos|paperless|docvault|docs|records)'; then
  block H4 "never list: deleting the owner's data (photos, documents, records, _keep) is not an agent action in any mode. Stage nothing; hand him the exact command."
fi

# ---- H4 — your-hand shapes (ROUTING §2): ask attended, block unattended ------------------------------------------------
yh=""
t="$body"; [ "$role" != interactive ] && t="$cmd"   # a block matches the full text; only the attended ask may skip heredoc data
# a) kubectl mutations: the edge/identity namespaces, the tunnel, TLS/Pocket ID manifests, pvc/pv/ns/sc/secret deletes, selectors, node ops
kmut='kubectl( +(-[a-zA-Z]|--[a-z-]+)([ =][^ ;&|]+)?)* +(apply|delete|patch|edit|scale|rollout|replace|create|set|label|annotate|cordon|drain|taint)\b'
if m "$kmut"; then
  k="$(printf '%s' "$t" | grep -Eo -- 'kubectl[^;&|]*' | head -1)"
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
# e) host power / k3s stop. The command-position checks read $tg: $t with each quoted grep/rg PATTERN argument blanked to QX —
# a `|` inside 'battery|shutdown' is regex alternation, not a pipe (overmind 2026-10-25: the LORD's UPS-journal read sent the owner
# a context-free ask card). Only literal patterns ($, ` excluded in "…"); the ssh / bash -c / systemctl checks still read $t.
tg="$(printf '%s' "$t" | sed -E ":a; s/(\b((e|f|z)?grep|rg)( +(-[^ '\"]+|QX))*) +('[^']*'|\"[^\"\$\`]*\")/\1 QX/; ta")"
{ { t0="$t"; t="$tg"; m "$cpos"'(reboot|shutdown|poweroff|halt)'"$wend" || m "$cpos"'(init|telinit) +[016sS]'"$wend"; r=$?; t="$t0"; [ $r = 0 ]; } \
  || m '\bssh\b[^;&|]*[[:space:]"'"$q"']'"$bp"'(sudo('"$sopt"')* +)?'"$bp"'(reboot|shutdown|poweroff|halt)'"$wend" \
  || m '\b(bash|sh|zsh|dash|ksh)( +-[a-zA-Z]+)* +-[a-zA-Z]*c +'"$bp"'(sudo('"$sopt"')* +)?'"$bp"'(reboot|shutdown|poweroff|halt)'"$wend" \
  || m 'systemctl('"$sopt"')* +((stop|disable|restart|mask|kill) +k3s|reboot|soft-reboot|poweroff|halt|kexec|rescue|emergency|(isolate|start) +(reboot|poweroff|halt|kexec|rescue|emergency)(\.target)?)\b' \
  || m "$cpos"'k3s-(killall|uninstall)\.sh'"$wend" || m '(>[[:space:]]*|\btee\b[^;&|]*)/proc/sysrq-trigger' \
  || m '\bipmitool\b[^;&|]*\bpower +(off|cycle|reset|soft)\b'; } && yh="host reboot / power-off / k3s stop"
# f) media deletion beyond staging; recursive rm on live host paths
medp='(/vol/rw/|/vol/ro/|/vol/nas2|/vol/nas3|/vol/media|MediaLibraries|/data/nas3|/data/nas2|/vol/user/)'
m "$rmw"'[^;&|]*'"$medp" && yh="rm on a media mount (stage into _TO_DELETE instead; the delete is the owner's tap)"
fdel "$medp" && yh="find -delete on a media mount"
rmr '(/vol|/opt|/var|/etc|/srv|~|\$HOME)' && yh="recursive rm on a live host path"
m '\bssh\b[^;&|]*(nas3|nas2)[^;&|]*'"$rmw"'[^;&|]*'"$rf" && yh="recursive rm over ssh on a NAS"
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
  t="$cmd"; u=""
  m "$g"' +push\b' && u="git push (the overlord pushes after verification)"
  m "$g"' +(update-ref|commit-tree)\b' && u="writing refs/objects by hand (git update-ref / commit-tree): commits go through agents/bin/commit-push"
  m "$g"' +branch( +[^;&|]*)? +(-f|--force|-M|-C|--move|--copy)\b' && u="git branch -f/-M/-C (moving a branch by hand)"
  fastfwd='^[[:space:]]*git( +-C +[^ ;&|]+)? +merge +--ff-only +origin/main[[:space:]]*$'   # the whole command is a fast-forward from origin: not "touching main"
  ff=0   # the exception holds only for a ONE-line command with no ; & | (2026-10-26 read: one ff line must not excuse its neighbours)
  case "$raw" in *$'\n'*|*';'*|*'&'*|*'|'*) ;; *) printf '%s' "$raw" | grep -Eq -- "$fastfwd" && ff=1;; esac
  [ "$ff" = 0 ] && \
  m "$g"' +(merge|rebase)[[:space:]][^;&|]*\bmain\b|'"$g"' +(switch|checkout) +main\b' && u="touching main (work stays on init/<id>)"
  if m 'notify[./]mobile_app_' && mb '\b(curl|wget|hass-cli|websocat)\b|/api/services/|call_service|'"$cpos"'ha +[a-z]'; then u="a raw phone push (unattended runs push only through agents/bin/push, the brief and the Ask the owner queue)"; fi
  if m '(ha\.infra.example|:8123)' && mb 'services/notify|/api/services/[a-z_]+/(send|delete|remove)'; then u="an HA send/delete service call"; fi
  [ -n "$u" ] && block H4 "unattended run ($who, $init): $u."
fi
exit 0
