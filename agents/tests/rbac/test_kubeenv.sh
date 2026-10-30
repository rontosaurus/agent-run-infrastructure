#!/usr/bin/env bash
# unit tests for agents/lib/kubeenv.sh (no cluster): headless+file → restricted; headless+file absent → admin + ONE drift line; attended → unchanged;
# force → restricted; the hint filter; agent-kubeconfig --check refuses a file that is not the SA.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); lib="$here/../../lib/kubeenv.sh"; fails=0
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir -p "$t/home/.kube"; printf '#!/bin/sh\necho "$*" >> %s/drift.log\n' "$t" > "$t/drift"; chmod +x "$t/drift"
run() { env -i PATH="$PATH" HOME="$t/home" XDG_RUNTIME_DIR="$t" AGENTS_TEST=1 KUBEENV_DRIFT="$t/drift" "$@"; }
eq() { if [ "$2" = "$3" ]; then echo "pass $1"; else echo "FAIL $1: got '$2' want '$3'"; fails=$((fails+1)); fi; }
adm="$t/home/.kube/config"; res="$t/home/.kube/agent-headless.config"
eq "attended, no file → admin default, no drift" "$(run "$lib" path)" "$adm"; eq "  no drift line" "$(cat "$t/drift.log" 2>/dev/null)" ""
echo x > "$res"
eq "attended, file present → unchanged (admin default)" "$(run "$lib" path)" "$adm"
eq "attended keeps its own KUBECONFIG" "$(run KUBECONFIG=/x/y "$lib" path)" "/x/y"
eq "headless + file → restricted" "$(run AGENT_ROLE=overseer "$lib" path)" "$res"
eq "systemd-style AGENT_KUBE=restricted + file → restricted" "$(run AGENT_KUBE=restricted "$lib" path)" "$res"
eq "force + file (attended caller) → restricted" "$(run "$lib" path force)" "$res"
eq "headless overrides an inherited admin KUBECONFIG" "$(run AGENT_ROLE=overseer KUBECONFIG="$adm" "$lib" path)" "$res"
rm -f "$res"
eq "headless + file absent → admin" "$(run AGENT_ROLE=overseer "$lib" path)" "$adm"
eq "  one drift line" "$(grep -c 'rbac: restricted kubeconfig' "$t/drift.log")" "1"
run AGENT_ROLE=overseer "$lib" path >/dev/null; eq "  second call inside the hour adds none" "$(grep -c 'rbac: restricted kubeconfig' "$t/drift.log")" "1"
eq "attended + file absent → still no drift/behaviour change" "$(run "$lib" path)" "$adm"
echo x > "$res"
eq "agent_kube_env exports for headless" "$(run AGENT_ROLE=overseer bash -c ". '$lib'; agent_kube_env; echo \$KUBECONFIG")" "$res"
eq "agent_kube_env is a no-op attended" "$(run bash -c ". '$lib'; agent_kube_env; echo \"[\${KUBECONFIG:-}]\"")" "[]"
f='Error from server (Forbidden): deployments.apps "x" is forbidden: User "system:serviceaccount:agents:agent-headless" cannot patch resource "deployments" in API group "apps" in the namespace "kube-system"'
eq "hint line" "$(printf '%s\n' "$f" | "$lib" hint | tail -1)" "rbac: forbidden patch deployments -n kube-system (headless identity) — see k8s/agent-rbac/README.md"
c='Error from server (Forbidden): namespaces is forbidden: User "system:serviceaccount:agents:agent-headless" cannot create resource "namespaces" in API group "" at the cluster scope'
eq "hint, cluster scope" "$(printf '%s\n' "$c" | "$lib" hint | tail -1)" "rbac: forbidden create namespaces -n (cluster) (headless identity) — see k8s/agent-rbac/README.md"
eq "hint passes other lines untouched" "$(printf 'plain\n' | "$lib" hint)" "plain"
eq "hint ignores other users" "$(printf 'User "bob" cannot get resource "pods"\n' | "$lib" hint | wc -l)" "1"
eq "agent-kubeconfig --check refuses a file that is not the SA" "$(AGENTS_TEST=1 AGENT_KUBECONFIG_OUT="$t/none" "$here/../../bin/agent-kubeconfig" --check >/dev/null 2>&1; echo $?)" "1"
# agent-kubeconfig end to end against a stub kubectl: file is mode 600, carries the stub token, argv never carries it, identity check passes
mkdir -p "$t/bin"; cat > "$t/bin/kubectl" <<'K'
#!/bin/sh
echo "$*" >> "$KLOG"
case "$*" in
  *"config view"*) printf 'https://127.0.0.1:6443' ;;
  *"jsonpath={.data.ca"*) printf 'Q0E=' ;;
  *"jsonpath={.data.token}"*) printf 'c3R1Yi10b2tlbg==' ;;
  *whoami*) printf 'system:serviceaccount:agents:agent-headless' ;;
esac
K
chmod +x "$t/bin/kubectl"
out="$t/home/.kube/built.config"
msg=$(AGENTS_TEST=1 PATH="$t/bin:$PATH" KLOG="$t/klog" AGENT_KUBECONFIG_OUT="$out" AGENT_KUBECONFIG_ADMIN="$adm" "$here/../../bin/agent-kubeconfig"); rc=$?
eq "agent-kubeconfig builds + verifies" "$rc" "0"
eq "  mode 600" "$(stat -c %a "$out")" "600"
eq "  token in the file" "$(grep -c 'token: stub-token' "$out")" "1"
eq "  token never in any kubectl argv" "$(grep -c 'stub-token' "$t/klog")" "0"
eq "  output never prints the token" "$(grep -c 'stub-token' <<<"$msg")" "0"

eq "  rollout marker written" "$([ -e "$t/home/.kube/.agent-headless.required" ] && echo yes || echo no)" "yes"
rm -f "$res"
eq "marker present + file missing → FAIL CLOSED (restricted path, not admin)" "$(run AGENT_ROLE=overseer "$lib" path 2>/dev/null)" "$res"
eq "  and says so on stderr" "$(run AGENT_ROLE=overseer "$lib" path 2>&1 >/dev/null | grep -c 'failing closed')" "1"
[ "$fails" = 0 ] && echo "kubeenv: all pass" || { echo "kubeenv: $fails FAIL"; exit 1; }
