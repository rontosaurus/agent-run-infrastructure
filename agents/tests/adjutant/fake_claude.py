#!/usr/bin/env python3
"""Stand-in for `claude -p` in the coordinate tests (CLAUDE_BIN). FAKE_ACTION: view | damage | hang | noview. Runs in the repo (cwd).
The prompt names the ask file on its 'Ask file:' line, as the real wrapper's does."""
import json, os, re, sys, time

prompt = sys.argv[sys.argv.index("-p") + 1]
ask = re.search(r"^Ask file: (.+)$", prompt, re.M).group(1)
act = os.environ.get("FAKE_ACTION", "view")
if act == "view":
    open(ask, "a").write("\n## View 2026-10-25T19:00:00-05:00\n- the thing is true — source: agents/ROUTING.md:1\nroute: scout\njudgment: A or B? · facts: x · sources: y\nheld back: nothing\n")
elif act == "damage":
    open(ask, "w").write("## View truncated")
elif act == "hang":
    open(ask, "a").write("\n## View 2026-10-25T19:00:00-05:00\n- half writ")  # a partial write, then killed
    sys.stdout.flush(); time.sleep(60)
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
if os.environ.get("FAKE_JUNK"):
    print('{"type": "assistant", "message": {"content": [{"type": "te')   # a torn line, as an interleaved writer leaves
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.05, "num_turns": 3, "duration_ms": 1000}))
if os.environ.get("FAKE_JUNK"):
    print(json.dumps({"type": "system", "subtype": "trailer"}))   # the result is not the last line
