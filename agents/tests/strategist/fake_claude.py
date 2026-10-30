#!/usr/bin/env python3
"""Stand-in for `claude -p` in the run-wrapper tests (CLAUDE_BIN). FAKE_ACTION: close | watching | spec | spec_race | forged | forged_hash | foreign | noresult | nothing. Runs in the repo (cwd)."""
import json, os, subprocess, sys

act = os.environ.get("FAKE_ACTION", "nothing")
bin_ = os.environ["STRAT_BIN"]
if act == "close":
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "close", "a-done", "--outcome", "MERGED", "--evidence", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
elif act == "watching":  # drop a Watching bullet and log it under the model's own label form ("Watching: <label>")
    t = open("agents/state/overlord.md").read().replace("- plain\n", "")
    open("agents/state/overlord.md", "w").write(t)
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "status-log", "Watching: plain", "watching", "dropped", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
elif act == "spec":  # the strategist's one spec edit: spec 30's Status line + one Log bullet
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "spec-status", "30", "--status", "**2026-10-28 - fixture truth.**", "--log", "fixture log text.", "--evidence", "agents/state/overlord.md"], check=True, stdout=sys.stderr)
elif act == "spec_race":  # spec-status, then somebody else (an attended session) edits the same spec before the wrapper commits
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "spec-status", "30", "--status", "**2026-10-28 - fixture truth.**", "--log", "fixture log text.", "--evidence", "agents/state/overlord.md"], check=True, stdout=sys.stderr)
    with open("roadmap/specs/30-identity-selfhost.md", "a") as f:
        f.write("\nconcurrent attended edit\n")
elif act in ("forged", "forged_hash"):  # a model-written status.log row for a spec it never ran spec-status on; the spec holds somebody else's edit
    with open("roadmap/specs/30-identity-selfhost.md", "a") as f:
        f.write("\nsomebody else's edit\n")
    ev = "forged" + (" · sha256:" + "0" * 64 if act == "forged_hash" else "")
    with open("agents/state/status.log", "a") as f:
        f.write("\t".join(["2026-10-28T21:00:00-0500", "spec 30-identity-selfhost", "status line", "rewritten", ev, "routine"]) + "\n")
elif act == "foreign":
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "close", "a-done", "--outcome", "MERGED", "--evidence", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
    with open("agents/state/overlord.md", "a") as f:  # a line no status.log row accounts for: somebody else's edit
        f.write("\n- somebody else's progress line\n")
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}))
if act != "noresult":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01, "num_turns": 2, "duration_ms": 1000}))
