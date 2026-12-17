"""Tests for the Agents view (agents/lib/agents_view.py, board.json `agents`, agents.json, the band's Agents block).
   python3 -m unittest discover -s agents/tests/board -v
Fixtures are synthetic transcripts under a temp ~/.claude; nothing here reads the real one. The band's JS is executed
for real when the `quickjs` module is importable (pip install quickjs in a venv); otherwise those tests are skipped."""
import importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "../../.."))
BOARD = os.path.join(ROOT, "agents/bin/board")
sys.path.insert(0, os.path.join(ROOT, "agents/lib"))
import agents_view  # noqa: E402

loader = importlib.machinery.SourceFileLoader("board_ag", BOARD)
board = importlib.util.module_from_spec(importlib.util.spec_from_loader("board_ag", loader))
loader.exec_module(board)

NOW = 1792970000.0     # a fixed "now" (2026-10-25 ~18:13 local on node1)
SECRET = ("sk-ant-api03-") + "A1b2C3d4" * 6   # H3-shaped; must never survive into the output


def ts(off):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW + off))


def asst(mid, off, model="claude-sonnet-5-5", i=10, out=100, rd=1000, w=50, text="PROMPT-TEXT-MUST-NOT-LEAK /home/agent/secret/path"):
    return json.dumps({"type": "assistant", "timestamp": ts(off), "sessionId": "s", "version": "2.1.0",
                       "message": {"id": mid, "model": model, "content": [{"type": "text", "text": text}],
                                   "usage": {"input_tokens": i, "output_tokens": out, "cache_read_input_tokens": rd,
                                             "cache_creation_input_tokens": w, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": w}}}})


class Fx(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agents-test-")
        self.home = os.path.join(self.tmp, "claude")
        self.proj = os.path.join(self.home, "projects")
        self.sess = os.path.join(self.home, "sessions")
        self.runs = os.path.join(self.tmp, "state/runs")
        self.cache = os.path.join(self.tmp, "cache/idx.json")
        for d in (self.proj, self.sess, self.runs):
            os.makedirs(d)
        self.alive = os.getpid()      # a pid that is certainly alive

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, path, lines, mtime_off=0):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        os.utime(path, (NOW + mtime_off, NOW + mtime_off))

    def session(self, sid, name, status="busy", pid=None, status_off=-30, started_off=-3600):
        json.dump({"pid": pid or self.alive, "sessionId": sid, "name": name, "status": status, "kind": "interactive",
                   "statusUpdatedAt": int((NOW + status_off) * 1000), "startedAt": int((NOW + started_off) * 1000),
                   "messagingSocketPath": "/secret/socket", "cwd": "/home/agent/private"}, open(os.path.join(self.sess, "%d.json" % (pid or self.alive)), "w"))

    def sub(self, psid, aid, meta, lines, mtime_off=-5, project="-home-agent-sessions-infra"):
        d = os.path.join(self.proj, project, psid, "subagents")
        self.write(os.path.join(d, "agent-%s.jsonl" % aid), lines, mtime_off)
        json.dump(meta, open(os.path.join(d, "agent-%s.meta.json" % aid), "w"))

    def build(self):
        return agents_view.build_agents(ROOT, NOW, self.proj, self.sess, self.cache, runs=self.runs, state=os.path.join(self.tmp, "state"))

    def standard(self):
        psid = "00000000-0000-4000-8000-3118c8ae2019"
        self.write(os.path.join(self.proj, "-home-agent-sessions-infra", psid + ".jsonl"),
                   [asst("m1", -3000, "claude-opus-5-5", out=500), asst("m2", -100, "claude-opus-5-5", i=5, out=250, rd=2000, w=10)])
        self.session(psid, "* LORD - wake")
        self.sub(psid, "run1", {"agentType": "worker", "description": "Roll out the thing", "toolUseId": "toolu_run", "finished": False},
                 [asst("s1", -400, out=70), asst("s2", -20, out=30)], mtime_off=-10)
        self.sub(psid, "done1", {"agentType": "scout", "description": "Inventory ports", "toolUseId": "toolu_done", "finished": True},
                 ["{not json", asst("d1", -900, "claude-haiku-5-5", out=40)], mtime_off=-800)
        return psid


class Build(Fx):
    def test_working_and_subagents(self):
        self.standard()
        a = self.build()
        self.assertEqual([w["title"] for w in a["working"]], ["* LORD - wake"])
        w = a["working"][0]
        self.assertEqual((w["role"], w["state"], w["model"]), ("ADJ", "busy", "opus-5-5"))   # a pre-rename LORD title reads as ADJ
        self.assertEqual(w["tokens"]["out"], 750)
        self.assertEqual(w["tokens"]["in"], 15)
        self.assertEqual(w["context"], 5 + 2000 + 10)              # last message: input + cache read + cache write
        self.assertGreater(w["usd"], 0)
        self.assertEqual([(s["type"], s["label"], s["outcome"]) for s in w["subagents"]], [("worker", "Roll out the thing", "running")])
        self.assertEqual(w["subagents"][0]["tokens"]["out"], 100)
        by = {s["label"]: s for s in a["subagents"]}
        self.assertEqual(by["Roll out the thing"]["outcome"], "running")
        self.assertEqual(by["Inventory ports"]["outcome"], "done")   # finished flag; the malformed line was skipped
        self.assertEqual(by["Inventory ports"]["tokens"]["out"], 40)
        self.assertEqual(by["Inventory ports"]["parent"], "* LORD - wake")
        self.assertTrue(by["Inventory ports"]["unpriced"])           # haiku-5-5 has no price row yet: flagged, not guessed
        self.assertEqual(a["subagents"][0]["label"], "Roll out the thing")   # newest first
        self.assertEqual(a["today"]["by_role"]["subagents"]["tokens"]["out"], 140)

    def test_headless_framework_roles(self):
        """80-band-adjutant: coordinator / strategist runs (cwd = the repo) are named roles, not attended sessions."""
        self.standard()
        for sid, stream, off in (("00000000-0000-4000-8000-271811b44be9", "coordinate-20261025-214904.jsonl", -20),
                                 ("00000000-0000-4000-8000-32574e45ce4f", "strategist-reconcile-20261025-2148.jsonl", -900)):
            self.write(os.path.join(self.proj, "-home-agent-sessions-infra", sid + ".jsonl"), [asst("h" + sid[:2], off, out=60)], mtime_off=off)
            self.write(os.path.join(self.runs, stream), ['{"type":"system","session_id":"%s"}' % sid], mtime_off=off)
        a = self.build()
        by = a["today"]["by_role"]
        self.assertEqual((by["coordinator"]["tokens"]["out"], by["strategist"]["tokens"]["out"]), (60, 60))
        self.assertEqual(by["attended"]["tokens"]["out"], 750)            # the ADJ session only
        live = {w["title"]: (w["role"], w["kind"], w["state"]) for w in a["working"]}
        self.assertEqual(live.get("coordinator"), ("COORDINATOR", "headless", "busy"))   # written 20 s ago
        self.assertNotIn("strategist reconcile", live)                   # 15 min quiet = finished, not listed

    def test_no_content_leaks(self):
        self.standard()
        blob = json.dumps(self.build())
        for needle in ("PROMPT-TEXT", "/home/agent", "secret/socket", "private"):
            self.assertNotIn(needle, blob)

    def test_idle_session_and_dead_pid(self):
        psid = self.standard()
        self.session(psid, "* LORD - wake", status="idle", status_off=-600)
        self.session("00000000-0000-4000-8000-199e22ab20f2", "ghost", pid=2 ** 22 + 12345)   # no such process
        a = self.build()
        self.assertEqual([w["title"] for w in a["working"]], ["* LORD - wake"])
        self.assertEqual((a["working"][0]["state"], a["working"][0]["idle_min"]), ("idle", 10))
        self.assertEqual(a["working"][0]["subagents"][0]["outcome"], "running")    # still running under an idle parent

    def test_stopped_and_error_outcomes(self):
        psid = self.standard()
        self.sub(psid, "stop1", {"agentType": "worker", "description": "Went quiet", "toolUseId": "toolu_q", "finished": False}, [asst("q1", -5000)], mtime_off=-4000)
        err = {"type": "user", "timestamp": ts(-300), "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_bad", "is_error": True, "content": "SECRET-TOOL-OUTPUT"}]}}
        with open(os.path.join(self.proj, "-home-agent-sessions-infra", psid + ".jsonl"), "a") as f:
            f.write(json.dumps(err) + "\n")
        self.sub(psid, "bad1", {"agentType": "worker", "description": "Failed one", "toolUseId": "toolu_bad", "finished": True}, [asst("b1", -600)], mtime_off=-300)
        a = self.build()
        by = {s["label"]: s["outcome"] for s in a["subagents"]}
        self.assertEqual((by["Went quiet"], by["Failed one"]), ("stopped", "error"))
        self.assertNotIn("SECRET-TOOL-OUTPUT", json.dumps(a))

    def test_subagent_cap_and_24h_window(self):
        psid = self.standard()
        for n in range(40):
            self.sub(psid, "x%02d" % n, {"agentType": "scout", "description": "bulk %d" % n, "toolUseId": "t%d" % n, "finished": True}, [asst("x%d" % n, -2000 - n)], mtime_off=-2000 - n)
        self.sub(psid, "old", {"agentType": "scout", "description": "too old", "toolUseId": "told", "finished": True}, [asst("o1", -30 * 3600)], mtime_off=-30 * 3600)
        a = self.build()
        self.assertEqual(len(a["subagents"]), agents_view.SUB_CAP)
        self.assertNotIn("too old", [s["label"] for s in a["subagents"]])

    def test_dispatched_overseer_and_tick_roles(self):
        osid = "00000000-0000-4000-8000-271811b44be9"
        self.write(os.path.join(self.proj, "-home-agent-sessions-framework-wt-40-demo", osid + ".jsonl"), [asst("o1", -60, out=300)], mtime_off=-30)
        open(os.path.join(self.runs, "40-demo.pid"), "w").write(str(self.alive))
        json.dump({"id": "40-demo", "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(NOW - 600))}, open(os.path.join(self.runs, "40-demo.json"), "w"))
        tsid = "00000000-0000-4000-8000-32574e45ce4f"
        self.write(os.path.join(self.proj, "-home-agent-sessions-infra", tsid + ".jsonl"), [asst("t1", -1000, out=900)], mtime_off=-900)
        self.write(os.path.join(self.runs, "tick-20261025-0603.jsonl"), [json.dumps({"type": "system", "session_id": tsid})], mtime_off=-900)
        a = self.build()
        self.assertEqual([(w["title"], w["role"], w["initiative"], w["state"]) for w in a["working"]], [("40-demo", "OVERSEER", "40-demo", "busy")])
        r = a["today"]["by_role"]
        self.assertEqual((r["overseers"]["tokens"]["out"], r["tick_sweep"]["tokens"]["out"]), (300, 900))

    def test_secretish_values_withheld(self):
        psid = self.standard()
        self.session(psid, "LORD " + SECRET)
        h3 = board.load_h3(ROOT)
        out = board.scrub_any(self.build(), h3)
        self.assertNotIn(SECRET, json.dumps(out))
        self.assertEqual(out["working"][0]["title"], board.WITHHELD)


class Incremental(Fx):
    def test_only_appended_bytes_are_parsed_and_half_line_waits(self):
        psid = self.standard()
        a1 = self.build()
        self.assertGreater(a1["scan"]["bytes_parsed"], 0)
        a2 = self.build()
        self.assertEqual((a2["scan"]["files_parsed"], a2["scan"]["bytes_parsed"]), (0, 0))   # nothing new: nothing read
        self.assertEqual(a2["working"][0]["tokens"], a1["working"][0]["tokens"])
        p = os.path.join(self.proj, "-home-agent-sessions-infra", psid + ".jsonl")
        line = asst("m3", -10, "claude-opus-5-5", out=111)
        with open(p, "a") as f:
            f.write(line[:40])                                   # a half-written tail line
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 750)
        with open(p, "a") as f:
            f.write(line[40:] + "\n")
        a3 = self.build()
        self.assertEqual(a3["working"][0]["tokens"]["out"], 861)
        self.assertEqual(a3["scan"]["files_parsed"], 1)
        self.assertLess(a3["scan"]["bytes_parsed"], 2 * len(line))

    def test_truncated_or_replaced_file_reparsed_and_corrupt_cache_ignored(self):
        psid = self.standard()
        self.build()
        p = os.path.join(self.proj, "-home-agent-sessions-infra", psid + ".jsonl")
        self.write(p, [asst("n1", -50, "claude-opus-5-5", out=7)])
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 7)
        open(self.cache, "w").write("{broken")
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 7)
        json.dump({"v": 1, "files": {"x": 1}}, open(self.cache, "w"))        # valid JSON, wrong shape: ignored, not stuck in error
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 7)
        self.assertEqual(oct(os.stat(self.cache).st_mode & 0o777), "0o600")
        self.assertNotIn("error", self.build())
        json.dump({"v": 1, "files": {"x": 1}}, open(self.cache, "w"))        # valid JSON, wrong shape: ignored, not stuck in error
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 7)
        self.assertEqual(oct(os.stat(self.cache).st_mode & 0o777), "0o600")
        self.assertNotIn("error", self.build())

    def test_repeated_message_id_counted_once(self):
        psid = "00000000-0000-4000-8000-be6b1427b766"
        self.write(os.path.join(self.proj, "-home-agent-sessions-infra", psid + ".jsonl"), [asst("dup", -50, out=10), asst("dup", -49, out=10)])
        self.session(psid, "dup")
        self.assertEqual(self.build()["working"][0]["tokens"]["out"], 10)

    def test_usage_ledger_parser_still_agrees(self):
        """The Agents view and `usage scan` share parse_line/counters: the same file gives the same totals."""
        psid = self.standard()
        u = agents_view.load_usage(self.proj)
        agg, _ = u.scan_file(__import__("pathlib").Path(self.proj) / "-home-agent-sessions-infra" / (psid + ".jsonl"))
        self.assertEqual(sum(c["output"] for c in agg.values()), 750)


class Wiring(Fx):
    # The full render runs bin/board in a subprocess on the wall clock (no clock override), so these fixtures must be
    # dated from the real "now"; the fixed 2026-10-25 NOW ages out of the 24 h subagent window as the calendar moves on.
    def setUp(self):
        super().setUp()
        global NOW
        self._now, NOW = NOW, time.time()

    def tearDown(self):
        global NOW
        NOW = self._now
        super().tearDown()

    def test_agents_only_writes_just_agents_json_and_full_render_includes_it(self):
        self.standard()
        out = os.path.join(self.tmp, "www")
        env = dict(os.environ, BOARD_CLAUDE_HOME=self.home, BOARD_AGENTS_CACHE=self.cache)
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "agents/state/runs"))
        shutil.copy(os.path.join(HERE, "overlord.fixture.md"), os.path.join(repo, "agents/state/overlord.md"))
        shutil.copytree(os.path.join(ROOT, "agents/hooks"), os.path.join(repo, "agents/hooks"))
        r = subprocess.run([sys.executable, BOARD, "--repo", repo, "--out", out, "--agents-only"], capture_output=True, text=True, env=env)
        self.assertNotEqual(r.returncode, 0)                      # refuses before a full render (no marker)
        r = subprocess.run([sys.executable, BOARD, "--repo", repo, "--out", out], capture_output=True, text=True, env=env)
        self.assertIn(r.returncode, (0, 2), r.stderr)
        self.assertTrue(os.path.exists(os.path.join(out, "agents.json")))
        m = json.load(open(os.path.join(out, "board.json")))
        self.assertEqual([w["title"] for w in m["agents"]["working"]], ["* LORD - wake"])
        page = open(os.path.join(out, "index.html")).read()
        self.assertIn("Roll out the thing", page)
        self.assertIn("c-agents", page)
        before = sorted(os.listdir(out))
        r = subprocess.run([sys.executable, BOARD, "--repo", repo, "--out", out, "--agents-only"], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(out)), before)
        self.assertEqual(json.load(open(os.path.join(out, "agents.json")))["working"][0]["title"], "* LORD - wake")

    def test_serve_allow_list(self):
        yml = open(os.path.join(ROOT, "k8s/board/board.yaml")).read()
        import re
        pat = re.search(r'OK = re\.compile\(r"(.*)"\)', yml).group(1)
        rx = re.compile(pat)
        self.assertTrue(rx.fullmatch("/agents.json"))
        for bad in ("/agents.json/", "/agents.jsonx", "/../agents.json", "/files/agents.json", "/.agents.json", "/agents.json.tmp.1"):
            self.assertFalse(rx.fullmatch(bad), bad)

    def test_fast_path_cost_is_bounded(self):
        self.standard()
        self.build()
        t = time.time()
        a = self.build()
        self.assertLess(time.time() - t, 1.0)
        self.assertEqual(a["scan"]["bytes_parsed"], 0)


try:
    import quickjs
except ImportError:
    quickjs = None


@unittest.skipUnless(quickjs, "quickjs not installed (python venv: pip install quickjs)")
class BandJs(Fx):
    """Run the real BAND_JS against a DOM stub and the real agents.json shape."""
    DOM = r"""
var __els={};
function El(tag){this.tag=tag;this.children=[];this.className='';this.style={};this._t='';this.dataset={}}
El.prototype.appendChild=function(c){this.children.push(c);return c};
Object.defineProperty(El.prototype,'textContent',{get:function(){return this._t+this.children.map(function(c){return c.textContent}).join('')},set:function(v){this._t=String(v);this.children=[]}});
var document={getElementById:function(i){return __els[i]||(__els[i]=new El('div'))},createElement:function(t){return new El(t)},createTextNode:function(t){var e=new El('#t');e._t=String(t);return e},addEventListener:function(){},hidden:false};
var window={addEventListener:function(){}};
var __timers=[];function setInterval(f,ms){__timers.push(f)}
var __resp={};function fetch(u){var r=__resp[u];return r===undefined?Promise.reject(new Error('net down')):Promise.resolve({ok:true,json:function(){return Promise.resolve(r)}})}
"""

    def run_js(self, agents, board_json=None, fail_agents=False):
        ctx = quickjs.Context()
        ctx.eval(self.DOM)
        ctx.eval("__resp={}")
        if board_json is not None:
            ctx.eval("__resp['/board.json']=%s" % json.dumps(board_json))
        if not fail_agents:
            ctx.eval("__resp['/agents.json']=%s" % json.dumps(agents))
        ctx.eval(board.BAND_JS)
        while ctx.execute_pending_job():
            pass
        return ctx.eval("__els['main'].textContent"), ctx

    def test_agents_block_renders_with_subagents_and_today(self):
        self.standard()
        a = json.loads(json.dumps(self.build()))
        a["generated_epoch"] = int(time.time()) - 10
        text, _ = self.run_js(a, {"rendered_epoch": int(time.time()), "cards": [], "strategist": {}})
        self.assertIn("agents · 1 busy / 1", text)
        self.assertIn("* LORD - wake", text)
        self.assertIn("opus-5-5", text)
        self.assertIn("ADJ · * LORD - wake", text)   # a pre-rename LORD title, labelled ADJ
        self.assertIn("↳ worker · Roll out the thing", text)
        self.assertIn("today ·", text)
        self.assertIn("ago", text)

    def test_agents_survive_board_down_and_garbage(self):
        text, _ = self.run_js({"working": "nope", "subagents": None, "today": 5, "generated_epoch": "x"}, board_json=None)
        self.assertIn("agents", text)
        text, _ = self.run_js({}, board_json=None, fail_agents=True)
        self.assertIn("no data", text)

    def test_hostile_strings_are_text_not_markup(self):
        a = {"generated_epoch": int(time.time()), "working": [{"title": "<img src=x onerror=alert(1)>", "role": "X", "model": "m", "state": "busy", "tokens": {}, "subagents": [{"type": "<b>", "label": "</script>", "running_min": 1, "tokens": {}}]}], "subagents": [], "today": None}
        text, ctx = self.run_js(a)
        self.assertIn("<img src=x onerror=alert(1)>", text)       # appears literally as text
        self.assertNotRegex(board.BAND_JS, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function")


if __name__ == "__main__":
    unittest.main()
