#!/usr/bin/env bash
# ntfy_publish.sh — the ONE place that publishes to the notification hub (docs/notify-hub.md §7; initiative 50-notify-hub, step 1).
# Sourced by agents/bin/notify; later senders (seerr, tracker, claude-login, ops) reuse it so the rules below live once, not at five call sites.
#   ntfy_publish <topic> <title> <message> [<click-url> [<priority 1-5> [<nocache 0|1>]]]
#     returns 0 only when the hub answered 200 (accepted, not "delivered"); anything else is a failure after ONE retry:
#     1 = the caller may fall back, 2 = refused and nothing sent, 4 = failed and this topic has NO fallback (`login-token`: the caller must not take the HA push).
#     A caller falls back on 1 only.
#     stderr carries a one-line reason ("hub answered 403", "hub unreachable", "no publisher token"), plus an `rbac:` hint line on a Forbidden; never a value or raw kubectl text.
#   ntfy_token                prints the publisher token (k8s Secret notify-hub/pub-notify-token, key `token`) — only ever into a $() or a pipe.
#                             In a sender pod (step 2) NTFY_TOKEN_FILE names that sender's own mounted token file instead, and kubectl is never called.
# Rules enforced here, by construction:
#   - NEVER sends Actions or Attach (the header set below is fixed: Authorization, Title, Click, Priority, Cache); a hostile message cannot add one (CR/LF stripped).
#   - Topic `login-token` ALWAYS gets `Cache: no` (a login token left in cache.db lives 72 h), whatever the caller passed, and every failure on it returns 4, a refused click or priority included.
#   - The whole request, token included, goes to curl on STDIN (`curl -K -`): the token and the message are never on argv, in a file, or in curl's environment.
#   - Reach: the ClusterIP http://203.0.113.11:8080, never the Ingress (docs/notify-hub.md §7).
#   - Transport: curl when it is on PATH; without it (the python:3.12-slim sender pods, step 2) the SAME header set goes over bash's /dev/tcp,
#     request on the pipe, Content-Length exact, 10 s cap. NTFY_TRANSPORT=tcp forces that path (tests). The same pod gets this file by ConfigMap.
# Test hooks (AGENTS_TEST=1 only; ignored otherwise): NTFY_URL (a local stub), NTFY_TEST_TOKEN (a fake token instead of the kubectl read). A moved hub must be
# loopback and must come with the fake token: a real token is never sent to an override.
# Needs bash 4+, base64, and curl >= 7.43 (data-raw) or coreutils timeout + wc for the /dev/tcp path.

_ntfy_base() { if [ "${AGENTS_TEST:-}" = 1 ] && [ -n "${NTFY_URL:-}" ]; then printf '%s' "$NTFY_URL"; else printf '%s' "http://203.0.113.11:8080"; fi; }

ntfy_token() {
  if [ "${AGENTS_TEST:-}" = 1 ] && [ -n "${NTFY_URL:-}" ]; then
    { [[ "$NTFY_URL" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] && [ -n "${NTFY_TEST_TOKEN:-}" ]; } || return 1
  fi
  if [ "${AGENTS_TEST:-}" = 1 ] && [ -n "${NTFY_TEST_TOKEN:-}" ]; then printf '%s' "$NTFY_TEST_TOKEN"; return 0; fi
  local t err
  if [ -n "${NTFY_TOKEN_FILE:-}" ]; then   # a sender pod: its own Secret, mounted read-only; never a kubectl read
    t=$(tr -d '[:space:]' < "$NTFY_TOKEN_FILE" 2>/dev/null) || return 1
    [[ "$t" =~ ^tk_[A-Za-z0-9]{29}$ ]] || return 1
    printf '%s' "$t"; return 0
  fi
  err=$(mktemp) || return 1
  t=$(kubectl -n notify-hub get secret pub-notify-token -o jsonpath='{.data.token}' 2>"$err" | base64 -d 2>/dev/null | tr -d '[:space:]')
  if [ -z "$t" ]; then
    if declare -F agent_rbac_hint >/dev/null; then agent_rbac_hint < "$err" | grep '^rbac:' >&2 || true; fi   # the derived hint only: raw kubectl text never reaches a log
    rm -f "$err"; return 1
  fi
  rm -f "$err"
  [[ "$t" =~ ^tk_[A-Za-z0-9]{29}$ ]] || return 1
  printf '%s' "$t"
}

_ntfy_cfg_q() {   # escape for a double-quoted curl config value: \ " and the control characters curl understands
  local s=$1
  s=${s//\\/\\\\}; s=${s//\"/\\\"}; s=${s//$'\n'/\\n}; s=${s//$'\t'/\\t}; s=${s//$'\r'/\\r}
  printf '%s' "$s"
}

_ntfy_hdr() {   # a header VALUE: no CR/LF (no header injection); non-ASCII -> RFC 2047 base64 (ntfy decodes it)
  local s=$1
  s=${s//$'\r'/ }; s=${s//$'\n'/ }
  if printf '%s' "$s" | LC_ALL=C grep -q '[^ -~]'; then printf '=?UTF-8?B?%s?=' "$(printf '%s' "$s" | base64 -w0)"; else printf '%s' "$s"; fi
}

_ntfy_once_tcp() {   # one attempt without curl: the same header set as _ntfy_once over bash's /dev/tcp (plain http to the ClusterIP only)
  local topic=$1 title=$2 msg=$3 click=$4 prio=$5 nocache=$6 tok=$7 host port code
  [[ "$(_ntfy_base)" =~ ^http://([A-Za-z0-9.-]+):([0-9]{1,5})$ ]] || { printf 000; return; }
  host=${BASH_REMATCH[1]}; port=${BASH_REMATCH[2]}
  code=$({
    printf 'POST /%s HTTP/1.1\r\nHost: %s:%s\r\nConnection: close\r\n' "$topic" "$host" "$port"
    printf 'Authorization: Bearer %s\r\n' "$tok"
    printf 'Title: %s\r\n' "$(_ntfy_hdr "$title")"
    [ -z "$click" ] || printf 'Click: %s\r\n' "$click"   # already a plain https URL (ntfy_publish): no space, CR or LF
    printf 'Priority: %s\r\n' "$prio"
    [ "$nocache" != 1 ] || printf 'Cache: no\r\n'
    printf 'Content-Length: %s\r\n\r\n%s' "$(printf '%s' "$msg" | wc -c)" "$msg"   # bytes, not characters: the body cannot spill into a second request
  } | timeout 10 bash -c 'exec 3<>"/dev/tcp/$1/$2" || exit 1; cat >&3; IFS=" " read -r _ c _ <&3; printf %s "$c"' _ "$host" "$port" 2>/dev/null) || true
  [[ "$code" =~ ^[0-9]{3}$ ]] || code=000
  printf '%s' "$code"
}

_ntfy_once() {   # one attempt; prints the HTTP status ("000" when curl itself failed)
  local topic=$1 title=$2 msg=$3 click=$4 prio=$5 nocache=$6 tok=$7 base code
  if [ "${NTFY_TRANSPORT:-}" = tcp ] || ! command -v curl >/dev/null 2>&1; then _ntfy_once_tcp "$@"; return; fi
  base=$(_ntfy_base)
  code=$({
    printf 'url = "%s/%s"\n' "$base" "$topic"
    printf 'request = "POST"\nsilent\nshow-error\nnoproxy = "*"\nmax-time = 10\noutput = "/dev/null"\nwrite-out = "%%{http_code}"\n'
    printf 'header = "Authorization: Bearer %s"\n' "$tok"
    printf 'header = "Title: %s"\n' "$(_ntfy_cfg_q "$(_ntfy_hdr "$title")")"
    [ -z "$click" ] || printf 'header = "Click: %s"\n' "$(_ntfy_cfg_q "$click")"
    printf 'header = "Priority: %s"\n' "$prio"
    [ "$nocache" != 1 ] || printf 'header = "Cache: no"\n'
    printf 'data-raw = "%s"\n' "$(_ntfy_cfg_q "$msg")"   # data-raw: a leading @ is text, not a file to upload
  } | curl -K - 2>/dev/null) || true
  printf '%s' "${code:-000}"
}

ntfy_publish() {
  local topic=${1:-} title=${2:-} msg=${3:-} click=${4:-} prio=${5:-3} nocache=${6:-0} tok code="" i lost=1 refused=2
  [[ "$topic" =~ ^[a-z][a-z0-9-]{0,30}$ ]] || { echo "ntfy_publish: bad topic" >&2; return 2; }
  [ "$topic" != login-token ] || { nocache=1; lost=4; refused=4; }
  [[ "$prio" =~ ^[1-5]$ ]] || { echo "ntfy_publish: priority must be 1-5" >&2; return "$refused"; }
  [ -z "$click" ] || [[ "$click" =~ ^https://[A-Za-z0-9.-]+(/[A-Za-z0-9._~:/?#@!$\&\(\)*+,\;=%-]*)?$ ]] || { echo "ntfy_publish: click must be a plain https URL" >&2; return "$refused"; }
  tok=$(ntfy_token) || { echo "no publisher token ($([ -n "${NTFY_TOKEN_FILE:-}" ] && echo "mounted token file" || echo "Secret notify-hub/pub-notify-token") unreadable or malformed)" >&2; return "$lost"; }
  for i in 1 2; do
    code=$(_ntfy_once "$topic" "$title" "$msg" "$click" "$prio" "$nocache" "$tok")
    if [ "$code" = 200 ]; then tok=""; return 0; fi
    [ "$i" = 2 ] || sleep "${NTFY_RETRY_SLEEP:-1}"
  done
  tok=""
  if [ "$code" = 000 ]; then echo "hub unreachable" >&2; else echo "hub answered $code" >&2; fi
  return "$lost"
}
