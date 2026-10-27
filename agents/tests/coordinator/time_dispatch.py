"""Time role-guard.py on the coordinator `dispatch` shape: real guard-bash, real `ceiling --live` (read-only on the live state files),
registry liveness (no HANDOFF_AGENTS_JSON), real git handoff checks. Uncached (ceiling cache removed each run) and cached."""
import importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
WT = Path(sys.argv[1]).resolve()
LIVE = "/home/agent/framework/agents/state"
ld = importlib.machinery.SourceFileLoader("ev", str(WT / "agents/bin/eval"))
spec = importlib.util.spec_from_loader("ev", ld); ev = importlib.util.module_from_spec(spec); ld.exec_module(ev)
scratch = Path(tempfile.mkdtemp(prefix="rg-time-", dir=os.environ.get("TMPDIR", "/tmp")))
repo = scratch / "repo"; repo.mkdir(); ev.rg_commit(repo, ev.RG_HANDOFFS); repo = repo.resolve()
sess = repo / "agents/state/sessions"; sess.mkdir(parents=True, exist_ok=True)
rstate = scratch / "rgstate"; (rstate / "roles").mkdir(parents=True)
(rstate / "roles" / "sess-test-1").write_text("coordinator\n")
(sess / "star-ADJ").write_text("adj-sid-1\t* ADJ - test\tcli-adj-1\n")
(sess / f"{os.getpid()}.json").write_text(json.dumps({"session_id": "cli-adj-1", "pid": os.getpid(), "cwd": "/home/agent/sessions"}))
(scratch / "cap.json").write_text(json.dumps({"live_roles_daily_usd": 1000}))
ceil = f"env CEILING_FILE={scratch}/cap.json CEILING_LEDGER={LIVE}/costs.tsv CEILING_USAGE={LIVE}/usage.tsv CEILING_ROLES={rstate}/roles {WT}/agents/bin/ceiling --live"
env = {k: v for k, v in os.environ.items() if k not in ("AGENT_ROLE", "AGENT_INITIATIVE", "HANDOFF_AGENTS_JSON")}
env.update(AGENT_EVAL="1", AGENTS_REPO=str(repo), ROLE_GUARD_STATE=str(rstate), ROLE_GUARD_CEILING=ceil, ROLE_GUARD_GUARD_BASH=str(WT / "agents/hooks/guard-bash.sh"))
pl = json.dumps({"session_id": "sess-test-1", "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/home/agent/sessions/roles/coordinator",
                 "tool_input": {"command": f"{repo}/agents/bin/dispatch demo agents/state/briefs/demo.md --handoff agents/state/handoffs/2026-10-25-1-demo.md"}})
def once():
    t = time.monotonic()
    r = subprocess.run([sys.executable, str(WT / "agents/hooks/role-guard.py")], input=pl, capture_output=True, text=True, env=env)
    return (time.monotonic() - t) * 1000, r.stdout.strip()[:160]
un, ca = [], []
for _ in range(5):
    try: (rstate / "ceiling-live").unlink()
    except FileNotFoundError: pass
    un.append(once())
for _ in range(5): ca.append(once())
print("uncached ms:", [round(x) for x, _ in un], "max", round(max(x for x, _ in un)))
print("cached ms:  ", [round(x) for x, _ in ca], "max", round(max(x for x, _ in ca)))
print("decision:", un[0][1] or "allow (no output)")
shutil.rmtree(scratch, ignore_errors=True)
