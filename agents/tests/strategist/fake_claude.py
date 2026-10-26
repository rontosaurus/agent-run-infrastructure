#!/usr/bin/env python3
"""Stand-in for `claude -p` in the run-wrapper tests (CLAUDE_BIN). FAKE_ACTION: close | foreign | noresult | nothing. Runs in the repo (cwd)."""
import json, os, subprocess, sys

act = os.environ.get("FAKE_ACTION", "nothing")
bin_ = os.environ["STRAT_BIN"]
if act == "close":
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "close", "a-done", "--outcome", "MERGED", "--evidence", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
elif act == "watching":  # drop a Watching bullet and log it under the model's own label form ("Watching: <label>")
    t = open("agents/state/overlord.md").read().replace("- plain\n", "")
    open("agents/state/overlord.md", "w").write(t)
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "status-log", "Watching: plain", "watching", "dropped", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
elif act == "foreign":
    subprocess.run([sys.executable, bin_, "--repo", os.getcwd(), "close", "a-done", "--outcome", "MERGED", "--evidence", "fake", "--rule", "routine"], check=True, stdout=sys.stderr)
    with open("agents/state/overlord.md", "a") as f:  # a line no status.log row accounts for: somebody else's edit
        f.write("\n- somebody else's progress line\n")
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}))
if act != "noresult":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01, "num_turns": 2, "duration_ms": 1000}))
