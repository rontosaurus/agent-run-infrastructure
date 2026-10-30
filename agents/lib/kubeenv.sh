#!/usr/bin/env bash
# kubeenv.sh — which kube identity does this caller get? (80-fv-rbac). Executable AND sourceable.
#   kubeenv.sh path [force]   → the kubeconfig path to use (restricted when headless or forced; else ~/.kube/config); never fails
#   kubeenv.sh hint           → stdin→stdout, appends ONE `rbac: forbidden …` line per kubectl Forbidden from the headless identity
# Sourced: agent_kube_path [force], agent_kube_env [force] (exports KUBECONFIG; a no-op for an attended caller), agent_rbac_hint.
# "Headless" = $AGENT_ROLE non-empty (the H4 definition) or AGENT_KUBE=restricted (a systemd unit that runs agent code without AGENT_ROLE).
# `force` is for fixed-purpose scripts that only need what the restricted identity grants (notify, kread, board pipelines): restricted for every caller.
# Attended callers (AGENT_ROLE empty, no force) are unchanged: this prints/exports nothing different from today.
# The restricted file is built by agents/bin/agent-kubeconfig (the overmind runs it after applying k8s/agent-rbac/). While it is ABSENT the helper falls
# back to the default kube config and writes ONE drift line an hour.
# FAIL CLOSED once rolled out (security review 10-29 #7): agent-kubeconfig drops the marker ~/.kube/.agent-headless.required; with the marker present and the
# file missing the helper still returns the restricted PATH, so kubectl errors loudly instead of a deleted file silently changing the identity.
# Test hooks (AGENTS_TEST=1 only): KUBEENV_DRIFT (a drift command to run instead of agents/bin/drift), HOME.
_kube_admin() { printf '%s' "$HOME/.kube/config"; }
_kube_restricted() { printf '%s' "$HOME/.kube/agent-headless.config"; }

agent_kube_path() {
  local want=0 r admin mark drift
  [ "${1:-}" = force ] && want=1
  [ -n "${AGENT_ROLE:-}" ] && want=1
  [ "${AGENT_KUBE:-}" = restricted ] && want=1
  admin="$(_kube_admin)"; r="$(_kube_restricted)"
  if [ "$want" = 0 ]; then printf '%s' "${KUBECONFIG:-$admin}"; return 0; fi
  if [ -r "$r" ] && [ -s "$r" ]; then printf '%s' "$r"; return 0; fi
  if [ -e "$(_kube_restricted).required" ] || [ -e "$HOME/.kube/.agent-headless.required" ]; then
    echo "kubeenv: $r is missing but the rollout marker exists — failing closed (kubectl will error); run agents/bin/agent-kubeconfig" >&2
    printf '%s' "$r"; return 0
  fi
  echo "kubeenv: rbac: $r absent — using the default kube config for a headless caller (k8s/agent-rbac/README.md)" >&2
  mark="${XDG_RUNTIME_DIR:-/tmp}/kubeenv-fallback-drift.$(id -u)"
  if [ ! -e "$mark" ] || [ -n "$(find "$mark" -mmin +60 2>/dev/null)" ]; then
    : > "$mark" 2>/dev/null
    drift=/home/agent/framework/agents/bin/drift
    [ "${AGENTS_TEST:-}" = 1 ] && [ -n "${KUBEENV_DRIFT:-}" ] && drift="$KUBEENV_DRIFT"
    "$drift" other - "rbac: restricted kubeconfig $r is absent — headless caller (${AGENT_ROLE:-forced}) fell back to the default kube config; run agents/bin/agent-kubeconfig (k8s/agent-rbac/README.md)" >/dev/null 2>&1 || true
  fi
  printf '%s' "$admin"
}

agent_kube_env() {
  if [ "${1:-}" != force ] && [ -z "${AGENT_ROLE:-}" ] && [ "${AGENT_KUBE:-}" != restricted ]; then return 0; fi
  KUBECONFIG="$(agent_kube_path "$@")"; export KUBECONFIG
}

agent_rbac_hint() {   # filter: pass stdin through; for each Forbidden naming the headless ServiceAccount add the one-line hint
  local line out="" verb kind ns
  while IFS= read -r line || [ -n "$line" ]; do
    printf '%s\n' "$line"
    case "$line" in *'system:serviceaccount:agents:agent-headless'*' cannot '*)
      verb=$(sed -nE 's/.* cannot ([a-z]+) resource.*/\1/p' <<<"$line")
      kind=$(sed -nE 's/.* resource "([^"]+)".*/\1/p' <<<"$line")
      ns=$(sed -nE 's/.* in the namespace "([^"]+)".*/\1/p' <<<"$line"); [ -n "$ns" ] || ns='(cluster)'
      printf 'rbac: forbidden %s %s -n %s (headless identity) — see k8s/agent-rbac/README.md\n' "${verb:-?}" "${kind:-?}" "$ns" ;;
    esac
  done
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  case "${1:-}" in
    path) agent_kube_path "${2:-}"; echo ;;
    hint) agent_rbac_hint ;;
    *)    echo "usage: kubeenv.sh path [force] | hint" >&2; exit 2 ;;
  esac
fi
