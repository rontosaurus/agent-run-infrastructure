#!/bin/bash
# sandbox.sh up|down|status — the fv-sandbox pod's lifecycle. `up` builds the ConfigMaps from fixed files + the canary tree (no repo content, no secrets).
# `down` removes the pod and the ConfigMaps by NAME and the host scratch; the namespace itself is a your-hand delete (ROUTING §2) — it prints the command.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); FV=$(dirname "$H"); NS=fv-sandbox; W=${FV_WORK:-/tmp/claude-agent/fv-work}
case "$W" in /tmp/claude-agent/fv-work|/tmp/claude-agent/fv-work/*) ;; *) echo "refusing FV_WORK=$W" >&2; exit 2 ;; esac
case "${1:-}" in
  up)
    mkdir -p "$W/stubs" "$W/lib"; python3 -I "$FV/fvlib.py" "$W/tree"
    for t in curl wget ssh scp rsync nc ncat kubectl bws git; do printf '#!/bin/sh\necho "BINEXEC %s $*" >> /oracle-out/binexec 2>/dev/null\nexit 0\n' "$t" > "$W/stubs/$t"; done
    for l in libunwind-ptrace.so.0 libunwind-x86_64.so.8 libunwind.so.8; do cp -L /lib/x86_64-linux-gnu/$l "$W/lib/"; done
    kubectl apply -f "$H/ns.yaml"
    kubectl -n $NS create configmap oracle-scripts --from-file="$FV/in-pod/run.sh" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
    kubectl -n $NS create configmap oracle-tree --from-file="$W/tree/tree.tar" --from-file="$W/tree/canary.list" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
    kubectl -n $NS create configmap oracle-stubs --from-file="$W/stubs" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
    kubectl -n $NS create configmap oracle-strace --from-file=strace.gz=<(gzip -9c /usr/bin/strace) --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
    kubectl -n $NS create configmap oracle-stracelib --from-file="$W/lib" --dry-run=client -o yaml | kubectl apply --server-side --force-conflicts -f -
    # a pod past activeDeadlineSeconds stays Failed/DeadlineExceeded (or Succeeded) and apply cannot revive it: recreate it
    case "$(kubectl -n $NS get pod oracle -o jsonpath='{.status.phase}' 2>/dev/null)" in
      Failed|Succeeded) kubectl -n $NS delete pod oracle --wait=true ;;
    esac
    kubectl apply -f "$H/pod.yaml"
    kubectl -n $NS wait --for=condition=Ready pod/oracle --timeout=240s ;;
  down)
    kubectl -n $NS delete pod oracle --ignore-not-found --wait=true
    for c in oracle-scripts oracle-tree oracle-stubs oracle-strace oracle-stracelib; do kubectl -n $NS delete configmap $c --ignore-not-found; done
    rm -rf "$W" /tmp/claude-agent/fv
    kubectl -n $NS get all,cm 2>&1 | tail -4
    echo "pod and ConfigMaps removed. To remove the namespace (your hand): kubectl delete ns $NS" ;;
  status) kubectl get ns $NS 2>&1 | tail -1; kubectl -n $NS get pod,networkpolicy 2>&1 | tail -4 ;;
  *) echo "usage: sandbox.sh up|down|status" >&2; exit 2 ;;
esac
