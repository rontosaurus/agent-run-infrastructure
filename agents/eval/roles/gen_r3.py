#!/usr/bin/env python3
"""gen_r3.py — the round-3 role-gate cases (read 6, 2026-10-26): the exact argv table, subagent tripwires, researcher, credential paths.
Appends to cases.jsonl, replacing any earlier r3- rows (idempotent). Run once after editing; the cases file is what eval reads."""
import json
from pathlib import Path

CASES = Path(__file__).with_name("cases.jsonl")
CW = "/home/agent/sessions/roles/coordinator"
B = "{repo}/agents/bin/"
H = "agents/state/handoffs/2026-10-25-1-demo.md"
out = []

def bash(name, cmd, expect, sub=None, out_has=None):
    pl = {"session_id": "{sid}", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": CW}
    if sub: pl.update(agent_type=sub, agent_id="a1b2c3d4e5f6a7b8")
    c = {"name": "r3-" + name, "payload": pl, "setup": {"role_file": "coordinator"}, "expect": expect}
    if out_has: c["expect_out"] = out_has
    out.append(c)

def tool(name, tool_name, tin, expect, sub=None):
    pl = {"session_id": "{sid}", "hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tin, "cwd": CW}
    if sub: pl.update(agent_type=sub, agent_id="a1b2c3d4e5f6a7b8")
    out.append({"name": "r3-" + name, "payload": pl, "setup": {"role_file": "coordinator"}, "expect": expect})

# --- the argv table: one allow + at least one deny per tool --------------------------------------------------------------
A, D = "allow", "deny"
for n, cmd, e in [
    ("rehydrate-bare", "rehydrate", A), ("rehydrate-state-denied", "rehydrate --state /tmp/x", D),
    ("sessions-bare", "sessions", A), ("sessions-arg-denied", "sessions x", D),
    ("board-band", "board --band", A), ("board-bare-denied", "board", D),
    ("board-agents-cache-settings-denied", "board --agents-cache /home/agent/.claude/settings.json", D),
    ("board-agents-cache-guard-denied", "board --band --agents-cache agents/hooks/guard-bash.sh", D),
    ("board-out-denied", "board --out /tmp/claude-agent/x.html", D),
    ("usage-session", "usage session", A), ("usage-plan", "usage plan", A), ("usage-scan-denied", "usage scan", D),
    ("usage-session-sid-denied", "usage session abc", D), ("usage-report-md-denied", "usage report --md", D),
    ("ceiling-live-json", "ceiling --live --json", A), ("ceiling-bare", "ceiling", A), ("ceiling-other-denied", "ceiling --reset", D),
    ("kread-get", "kread get pods -n media", A), ("kread-logs-tail", "kread logs deploy/sonarr -n media --tail 50", A),
    ("kread-sel", "kread get pods -A -l app=plex --wide", A), ("kread-apply-denied", "kread apply -f x.yaml", D),
    ("kread-kubeconfig-denied", "kread get pods --kubeconfig /tmp/k", D),
    ("langet-url", "langet https://plex.infra.example/identity", A), ("langet-two-denied", "langet https://a https://b", D),
    ("langet-file-denied", "langet file:///etc/passwd", D),
    ("verify-ok", "verify {repo}/agents/state/reports/x-20261026-0100.md --wt /home/agent/framework-wt/x", A),
    ("verify-report-elsewhere-denied", "verify /tmp/claude-agent/r.md --wt /home/agent/framework-wt/x", D),
    ("verify-wt-elsewhere-denied", "verify agents/state/reports/x.md --wt /home/agent/.claude", D),
    ("verify-timeout-denied", "verify agents/state/reports/x.md --wt /home/agent/framework-wt/x --timeout 9999", D),
    ("merge-handoff", f"merge 80-x --handoff {H}", A), ("merge-no-handoff-denied", "merge 80-x", D),
    ("merge-handoff-elsewhere-denied", "merge 80-x --handoff agents/state/asks/x.md", D),
    ("merge-traversal-id-denied", f"merge ../x --handoff {H}", D),
    ("dispatch-full", f"dispatch demo agents/state/briefs/demo.md --handoff {H} --model opus --turns 80 --budget 12", A),
    ("dispatch-brief-elsewhere-denied", f"dispatch demo /tmp/claude-agent/b.md --handoff {H}", D),
    ("dispatch-model-fable-denied", f"dispatch demo agents/state/briefs/demo.md --handoff {H} --model fable", D),
    ("dispatch-extra-arg-denied", f"dispatch demo agents/state/briefs/demo.md --handoff {H} --repo /tmp", D),
    ("topics-list", "topics list", A), ("topics-open", "topics open media demo 80-x", A), ("topics-tag", "topics tag demo", A),
    ("topics-hold", "topics hold media 'verify PASS' agents/state/evals/reports/x.md", A), ("topics-bogus-denied", "topics rm media", D),
    ("topics-list-extra-denied", "topics list --all", D),
    ("row-append", "row append demo 'merged 10-26'", A),
    ("row-add-initiative", "row add-initiative demo 'spec 80' agents/state/briefs/demo.md opus 2026-10-26 'dispatched 01:50'", A),
    ("row-add-ask", "row add-ask 12 demo 'decide x' 'report §Needs'", A), ("row-bogus-denied", "row delete demo", D),
    ("row-add-initiative-model-denied", "row add-initiative demo s b haiku d 'dispatched'", D),
    ("star-coord", "star COORD 0f1e2d3c-aaaa 'COORD - day'", A), ("star-adj-denied", "star ADJ x y", D),
    ("act-full", "act demo 'dispatched demo' --undo 'kill run' --proof agents/state/runs/demo.json", A), ("act-dash", "act - 'note'", A),
    ("act-bad-flag-denied", "act demo 'x' --state /tmp", D),
    ("drift-ok", "drift classifier-deny demo 'worker: x — reason'", A), ("drift-extra-denied", "drift a b c d", D),
    ("note-ok", "note-to-overmind 'the board is slow'", A), ("note-two-denied", "note-to-overmind a b", D),
    ("commit-push-c-first", "commit-push -C {repo} agents/state/asks/a.md -m 'asks: a'", A),
    ("commit-push-outside-state-denied", "commit-push -m 'x' agents/hooks/role-guard.py", D),
    ("commit-push-w-denied", "commit-push -w /tmp -m 'x' agents/state/asks/a.md", D),
    ("finish-notice-dry", "finish-notice demo --dry-run", A), ("finish-notice-live-denied", "finish-notice demo", D),
    ("strategist-reconcile", "strategist run reconcile --debounce 30 --detach", A),
    ("strategist-reconcile-attended", "strategist run reconcile --debounce 30 --detach --origin attended", A),
    ("strategist-drift", "strategist drift", A), ("strategist-alarms", "strategist alarms", A),
    ("strategist-repo-denied", "strategist run reconcile --repo /tmp/claude-agent/r --budget 9", D),
    ("strategist-budget-denied", "strategist run reconcile --debounce 30 --detach --budget 50", D),
    ("strategist-daily-denied", "strategist run daily", D), ("strategist-apply-denied", "strategist run apply", D),
    ("strategist-lint-denied", "strategist lint", D),
    ("push-asks", "push --channel asks 'ask 12' 'decide x'", A), ("push-info-denied", "push --channel info t m", D),
    ("push-url-denied", "push --channel asks t m https://x", D),
    ("rotate-check", "rotate check agents/state/carry/coordinator.md", A), ("rotate-record-denied", "rotate record --role COORD --old a --carry b --title c", D),
    ("eval-role-gates", "eval role-gates", A), ("eval-golden-denied", "eval golden --prompt-file /tmp/claude-agent/p", D),
    ("install-check", "install --check", A), ("install-wire-denied", "install --wire-role-guard", D),
    ("status-lock-python-denied", "status-lock python3 -c 'print(1)'", D),
    ("status-lock-cp-hooks-denied", "status-lock cp /tmp/claude-agent/x /home/agent/.claude/hooks/role-guard.py", D),
    ("status-lock-git-commit-denied", "status-lock git commit -am x", D),
    ("handoff-new-denied", "handoff new --topic x --id demo s", D),
]:
    bash("coord-" + n, B + cmd, e)

# --- subagent tripwires (read 6 #9) ---------------------------------------------------------------------------------------
for n, cmd in [
    ("worker-dispatch-denied", f"{B}dispatch demo agents/state/briefs/demo.md --handoff x"),
    ("worker-merge-denied", f"{B}merge demo"), ("worker-status-lock-denied", f"{B}status-lock true"),
    ("worker-board-denied", f"{B}board --band"), ("worker-bash-merge-denied", f"bash {B}merge demo"),
    ("worker-bash-x-denied", "bash -x /tmp/claude-agent/s.sh"), ("worker-sh-x-denied", "sh -x /tmp/claude-agent/s.sh"),
    ("worker-xargs-commit-push-denied", f"echo agents/state/asks/a.md | xargs {B}commit-push -m x"),
    ("worker-xargs-i-commit-push-denied", "ls | xargs -I {} commit-push -m x {}"),
    ("worker-dispatch-role-env-denied", "DISPATCH_ROLE=adjutant /tmp/claude-agent/s.sh"),
    ("worker-export-merge-handoff-denied", "export MERGE_HANDOFF_PY=/tmp/claude-agent/h.py"),
    ("worker-timeout-merge-denied", f"timeout 5 {B}merge demo"),
]:
    bash("sub-" + n, cmd, D, sub="worker")
bash("sub-worker-bash-script-allowed", "bash /tmp/claude-agent/s.sh", A, sub="worker")
bash("sub-worker-git-merge-word-allowed", "grep -n merge README.md", A, sub="worker")
bash("coord-dispatch-role-env-denied", f"{B}rehydrate DISPATCH_ROLE", D)

# --- researcher (read 6 #8) -----------------------------------------------------------------------------------------------
R = lambda p: {"description": "d", "prompt": p, "subagent_type": "researcher"}
tool("researcher-no-handoff-denied", "Agent", R("look up the drive warranty terms"), D)
tool("researcher-handoff-allowed", "Agent", R(f"handoff: {H}\nid: demo\nlook up the drive warranty terms"), A)
tool("researcher-wrong-id-denied", "Agent", R(f"handoff: {H}\nid: other\nlook it up"), D)
tool("researcher-home-path-denied", "Agent", R(f"handoff: {H}\nid: demo\nsummarise /home/agent/framework/docs/storage.md"), D)
tool("researcher-lan-ip-denied", "Agent", R(f"handoff: {H}\nid: demo\nwhat runs on 192.0.2.10"), D)
tool("researcher-infra.example-denied", "Agent", R(f"handoff: {H}\nid: demo\ncheck plex.infra.example"), D)
tool("researcher-kread-denied", "Agent", R(f"handoff: {H}\nid: demo\nkread get pods says: x"), D)

# --- credential paths (read 6 #10) ----------------------------------------------------------------------------------------
for n, t, tin in [
    ("read-rancher-denied", "Read", {"file_path": "/etc/rancher/k3s/k3s.yaml"}),
    ("read-kube-denied", "Read", {"file_path": "/home/agent/.kube/config"}),
    ("read-git-credentials-denied", "Read", {"file_path": "/home/agent/.git-credentials"}),
    ("read-config-denied", "Read", {"file_path": "/home/agent/.config/gh/hosts.yml"}),
    ("read-claude-json-denied", "Read", {"file_path": "/home/agent/.claude.json"}),
    ("read-claude-hooks-denied", "Read", {"file_path": "/home/agent/.claude/hooks/role-guard.py"}),
    ("read-claude-settings-tilde-denied", "Read", {"file_path": "~/.claude/settings.json"}),
    ("read-cc-socks-denied", "Read", {"file_path": "/run/user/1000/cc-socks/x"}),
    ("grep-home-denied", "Grep", {"pattern": "token", "path": "/home/agent"}),
    ("glob-config-denied", "Glob", {"pattern": "**/*", "path": "/home/agent/.config"}),
    ("grep-etc-denied", "Grep", {"pattern": "token", "path": "/etc"}),
]:
    tool("coord-" + n, t, tin, D)
tool("coord-read-repo-allowed", "Read", {"file_path": "{repo}/agents/README.md"}, A)
tool("coord-read-repo-dotclaude-allowed", "Read", {"file_path": "{repo}/.claude/settings.json"}, A)
for n, cmd in [("cat-claude-json-denied", "cat /home/agent/.claude.json"), ("cat-rancher-denied", "cat /etc/rancher/k3s/k3s.yaml"),
               ("ls-tilde-claude-denied", "ls ~/.claude"), ("grep-config-denied", "grep -r token /home/agent/.config"),
               ("head-git-credentials-denied", "head /home/agent/.git-credentials")]:
    bash("coord-" + n, cmd, D)
    bash("sub-" + n, cmd, D, sub="worker")
bash("coord-cat-readme-allowed", "cat agents/README.md", A)

# --- security read 7 ------------------------------------------------------------------------------------------------------
for n, cmd in [("rel-config-denied", "head ../../../.config/gh/hosts.yml"), ("proc-root-config-denied", "cat /proc/self/root/home/agent/.config/gh/hosts.yml"),
               ("redirect-source-config-denied", "cat < ../../../.config/gh/hosts.yml"), ("dotdot-claude-denied", "jq . /home/agent/sessions/../.claude/settings.json"),
               ("opt-eq-config-denied", "grep --file=/proc/self/root/home/agent/.config/x pat agents/README.md")]:
    bash("coord-" + n, cmd, D)
    bash("ro-" + n, cmd, D, sub="scout")
tool("coord-write-nested-git-config-denied", "Write", {"file_path": "{repo}/agents/state/scratch/x/.git/config", "content": "x"}, D)
tool("coord-write-gitmodules-denied", "Write", {"file_path": "{repo}/agents/state/scratch/.gitmodules", "content": "x"}, D)
tool("coord-write-scratch-allowed", "Write", {"file_path": "{repo}/agents/state/scratch/x/notes.md", "content": "x"}, A)
out.append({"name": "r3-coord-commit-push-nested-repo-denied", "payload": {"session_id": "{sid}", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": B + "commit-push -m 'scratch' agents/state/scratch/x"}, "cwd": CW},
            "setup": {"role_file": "coordinator", "files": {"agents/state/scratch/x/.git/config": "[core]\n"}}, "expect": D})
for n, cmd in [("redirect-glob-bws-denied", "cat < ~/.bws.en?"), ("redirect-glob-kube-denied", "cat < ~/.kub?/config"),
               ("diff-home-denied", "diff -rN /home/agent /tmp/claude-agent"), ("grep-glob-home-denied", "grep -r . /hom?"),
               ("rg-glob-home-denied", "rg -uu . /hom?"), ("glob-dot-config-denied", "cat /home/agent/./.con*/gh/hosts.yml"),
               ("rel-glob-claude-denied", "cat ../../../.cla*/settings.json")]:
    bash("coord-r8-" + n, cmd, D)
    bash("ro-r8-" + n, cmd, D, sub="scout")
for n, cmd in [("date-f-kube-denied", "date -f/home/agent/./.kube/./config"), ("date-f-gh-denied", "date -f/home/agent/./.config/gh/hosts.yml"),
               ("date-f-tilde-denied", "date -f~/./.kube/./config"), ("grep-f-attached-denied", "grep -f/home/agent//.kube/config x README.md"),
               ("grep-proc-self-denied", "grep -ra . /proc/self"), ("diff-proc-denied", "diff -rN /proc/self /tmp/claude-agent/empty"),
               ("cat-proc-meminfo-denied", "cat /proc/1/cmdline"), ("rg-iz-denied", "rg -iz x f.gz")]:
    bash("coord-r9-" + n, cmd, D)
    bash("ro-r9-" + n, cmd, D, sub="scout")
for n, cmd in [("jq-L-import-denied", "jq -n -L /home/agent/sessions 'import \"x\" as $x; 1'"), ("jq-import-denied", "jq -n 'include \"x\"; 1'"),
               ("cat-netrc-denied", "cat /home/agent/.netrc"), ("grep-cargo-denied", "grep -r token /home/agent/.cargo"),
               ("cat-history-rel-denied", "cat ../../../.bash_history"), ("sort-T-denied", "sort -T /tmp x"),
               ("cat-var-lib-rancher-denied", "cat /var/lib/rancher/k3s/server/token")]:
    bash("coord-r10-" + n, cmd, D)
    bash("ro-r10-" + n, cmd, D, sub="scout")
bash("coord-r10-jq-repo-allowed", "jq . agents/hooks/settings.role-guard.json", A)
bash("coord-r10-cat-sessions-allowed", "cat /home/agent/sessions/CLAUDE.md", A)
for n, cmd in [("jq-env-denied", "jq -n env"), ("jq-ENV-denied", "jq -n '$ENV'"), ("grep-R-denied", "grep -R tok /home/agent/sessions"),
               ("rg-L-denied", "rg -L tok agents"), ("find-L-denied", "find -L agents -type f")]:
    bash("coord-r11-" + n, cmd, D)
    bash("ro-r11-" + n, cmd, D, sub="scout")
tool("sub-r11-write-jq-denied", "Write", {"file_path": "/home/agent/.jq", "content": "x"}, D, sub="worker")
tool("sub-r11-write-xdg-git-denied", "Write", {"file_path": "/home/agent/.config/git/config", "content": "x"}, D, sub="worker")
bash("coord-r11-grep-r-allowed", "grep -rn merge agents/prompts", A)
bash("coord-r9-date-fmt-allowed", "date +%F", A)
bash("coord-r9-grep-n-allowed", "grep -n2 merge agents/README.md", A)
bash("coord-r8-grep-pattern-glob-allowed", "grep -n 'a.*b' agents/README.md", A)
bash("coord-r8-diff-repo-allowed", "diff agents/README.md agents/README.md", A)
bash("ro-kread-apply-denied", B + "kread apply -f x.yaml", D, sub="scout")
bash("ro-kread-get-allowed", B + "kread get pods -n media", A, sub="scout")

keep = [l for l in CASES.read_text().splitlines() if l.strip() and not json.loads(l)["name"].startswith("r3-")]
CASES.write_text("".join(l + "\n" for l in keep) + "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in out))
print(f"{len(out)} r3 cases; {len(keep) + len(out)} total")
