"""Tests for strategist's live routing (--to-live / --headless), `apply`, `heartbeat`, `lint --explain / --apply-check`, and the shapes doc.
python3 -m unittest discover -s agents/tests/strategist -v"""
import importlib.machinery, importlib.util, os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import BIN, REPO, SEEDS, Fixture, ago, git, run  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def load_mod():
    ld = importlib.machinery.SourceFileLoader("strategist_mod", BIN)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("strategist_mod", ld))
    ld.exec_module(m)
    return m


class Live(Fixture):
    def setUp(self):
        super().setUp()
        os.environ["CLAUDE_BIN"] = os.path.join(HERE, "fake_claude.py")
        os.environ["STRAT_BIN"] = BIN
        os.environ["STRATEGIST_NO_DEFER"] = "1"
        os.environ.pop("STRATEGIST_SEND", None)
        os.chmod(os.path.join(HERE, "fake_claude.py"), 0o755)
        self.sd = os.path.join(self.repo, "agents/state/sessions")
        self.commit(ago(1), "seed")
        self.state = os.path.join(self.repo, "agents/state")

    def star(self, pid=None, sid="sess-1", cli="cli-1", reg_sid=None):
        self.w("agents/state/sessions/star-STRAT", "%s\t* STRAT - 10-26\t%s\n" % (sid, cli))
        if pid is not None:
            self.w("agents/state/sessions/%s.json" % (reg_sid or cli), '{"session_id": "%s", "role": "strategist", "pid": %d}' % (reg_sid or cli, pid))

    def dead_pid(self):
        p = subprocess.Popen(["true"]); p.wait()
        return p.pid

    def go(self, *args, mode="reconcile", action="nothing"):
        os.environ["FAKE_ACTION"] = action
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", mode, "--origin", "attended"] + list(args), capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def ledger(self):
        f = os.path.join(self.state, "costs.tsv")
        return open(f).read() if os.path.exists(f) else ""

    def test_live_routes_without_claude(self):
        self.star(pid=os.getpid())
        os.environ["CLAUDE_BIN"] = "/nonexistent/claude"  # a claude call would blow up
        rc, out = self.go("--path", "agents/state/runs/x.findings.md")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.strip(), "to-live: * STRAT - 10-26")
        self.assertIn("strategist-reconcile", self.ledger())
        self.assertIn("skipped-to-live", self.ledger())
        log = open(os.path.join(self.state, "runs/strategist-to-live.log")).read()
        self.assertIn("strategist: reconcile · agents/state/runs/x.findings.md · origin attended", log)
        self.assertFalse(os.path.exists(os.path.join(self.state, "strategist.json")))

    def test_daily_and_weekly_never_route_to_live(self):
        # review 15: a scheduled run found a live-but-idle seat on 2026-10-30, queued a line nobody read and wrote no brief
        for mode in ("daily", "weekly"):
            self.star(pid=os.getpid())
            if os.path.exists(os.path.join(self.state, "strategist.json")):
                os.remove(os.path.join(self.state, "strategist.json"))
            before = self.ledger()
            rc, out = self.go(mode=mode)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("to-live", out, mode)
            self.assertNotIn("skipped-to-live", self.ledger()[len(before):], mode)
            self.assertFalse(os.path.exists(os.path.join(self.state, "runs/strategist-to-live.log")), mode)
            self.assertTrue(os.path.exists(os.path.join(self.state, "strategist.json")), mode)  # the headless run happened
            rc, dry = self.go("--dry", mode=mode)
            self.assertNotIn("to-live", dry, mode)
            self.assertIn("--permission-mode dontAsk", dry, mode)
        self.assertIn("--max-turns 30", self.go("--dry", mode="daily")[1])
        self.assertIn("--max-turns 20", self.go("--dry", mode="weekly")[1])

    def test_reconcile_attended_apply_still_route_to_live(self):
        self.star(pid=os.getpid())
        for mode in ("reconcile", "attended", "apply"):
            rc, out = self.go("--dry", "--path", "agents/state/brief/2026-10-25-weekly.md", mode=mode)
            self.assertEqual(out.strip(), "to-live: * STRAT - 10-26", mode)

    def test_path_with_control_char_rejected(self):
        self.star(pid=os.getpid())
        for bad in ("a\tb", "a\nb", "a\rb"):
            rc, out = self.go("--path", bad)
            self.assertEqual(rc, 2, out)
            self.assertIn("tab, CR or newline", out)
        self.assertFalse(os.path.exists(os.path.join(self.state, "runs/strategist-to-live.log")))

    def test_live_matches_field_one_and_default_path(self):
        self.star(pid=os.getpid(), sid="sess-1", cli="other", reg_sid="sess-1")
        rc, out = self.go()
        self.assertIn("to-live:", out)
        self.assertIn("reconcile · - · origin attended", open(os.path.join(self.state, "runs/strategist-to-live.log")).read())

    def test_send_command_is_called_with_id_and_message(self):
        self.star(pid=os.getpid())
        sink = os.path.join(self.tmp, "sent")
        sender = os.path.join(self.tmp, "send.sh")
        open(sender, "w").write('#!/bin/sh\nprintf "%%s|%%s\\n" "$1" "$2" > %s\n' % sink)
        os.chmod(sender, 0o755)
        os.environ["STRATEGIST_SEND"] = sender
        try:
            rc, out = self.go("--path", "p")
        finally:
            os.environ.pop("STRATEGIST_SEND")
        self.assertEqual(open(sink).read().strip(), "sess-1|strategist: reconcile · p · origin attended")

    def test_dead_pid_runs_headless(self):
        self.star(pid=self.dead_pid())
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("to-live", out)
        self.assertTrue(os.path.exists(os.path.join(self.state, "strategist.json")))
        self.assertTrue(os.path.exists(os.path.join(self.sd, "%s.json" % "cli-1")))  # not pruned

    def test_unmatched_registry_id_is_not_live(self):
        self.star(pid=os.getpid(), reg_sid="someone-else")
        self.assertNotIn("to-live", self.go("--dry")[1])

    def test_no_star_file_runs_headless(self):
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("to-live", out)
        self.assertTrue(os.path.exists(os.path.join(self.state, "strategist.json")))

    def test_headless_forces_old_path(self):
        self.star(pid=os.getpid())
        rc, out = self.go("--headless")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("to-live", out)
        self.assertTrue(os.path.exists(os.path.join(self.state, "strategist.json")))

    def test_dry_live_and_not_live(self):
        self.star(pid=os.getpid())
        rc, out = self.go("--dry")
        self.assertEqual(out.strip(), "to-live: * STRAT - 10-26")
        self.assertEqual(self.ledger(), "")
        self.assertFalse(os.path.exists(os.path.join(self.state, "runs/strategist-to-live.log")))
        rc, out = self.go("--dry", "--headless")
        self.assertIn("--max-turns 20", out)
        self.assertNotIn("to-live", out)
        os.remove(os.path.join(self.sd, "star-STRAT"))
        self.assertIn("--permission-mode dontAsk", self.go("--dry")[1])

    def test_apply_dry_command_has_path_and_no_push(self):
        rc, out = self.go("--dry", "--path", "agents/state/brief/2026-10-25-weekly.md", mode="apply")
        self.assertEqual(rc, 0, out)
        self.assertIn("agents/state/brief/2026-10-25-weekly.md", out)
        self.assertIn("--max-turns 20", out); self.assertIn("--max-budget-usd 1.5", out)
        allow = out.split("--allowedTools")[1].split("--disallowedTools")[0]
        self.assertNotIn("Bash(agents/bin/push *)", allow)

    def test_heartbeat_subcommand(self):
        hb = os.path.join(self.tmp, "hb.sh")
        sink = os.path.join(self.tmp, "hb.out")
        open(hb, "w").write('#!/bin/sh\necho "$STRATEGIST_JSON" > %s\n' % sink)
        os.chmod(hb, 0o755)
        env = dict(os.environ, STRATEGIST_HEARTBEAT_BIN=hb)
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "heartbeat", "apply"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        import json
        h = json.load(open(os.path.join(self.state, "strategist.json")))
        self.assertEqual((h["mode"], h["last_rc"]), ("apply", 0))
        self.assertTrue(h["last_ok"])
        self.assertEqual(open(sink).read().strip(), os.path.join(self.state, "strategist.json"))
        bad = os.path.join(self.tmp, "bad.sh")
        open(bad, "w").write("#!/bin/sh\nexit 3\n"); os.chmod(bad, 0o755)
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "heartbeat", "daily"], env=dict(os.environ, STRATEGIST_HEARTBEAT_BIN=bad), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)  # a failing heartbeat is non-fatal


class Shapes(unittest.TestCase):
    def test_explain_prints_doc(self):
        rc, out = run(REPO, "lint", "--explain")
        self.assertEqual(rc, 0)
        self.assertEqual(out, open(os.path.join(REPO, "docs/strategist-shapes.md")).read())
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, "docs"))
            open(os.path.join(tmp, "docs/strategist-shapes.md"), "w").write("fixture doc\n")
            self.assertEqual(run(tmp, "lint", "--explain"), (0, "fixture doc\n"))
        finally:
            shutil.rmtree(tmp)

    def test_doc_matches_lint_constants(self):
        m = load_mod()
        doc = open(os.path.join(REPO, "docs/strategist-shapes.md")).read()

        def bullet(name):
            return re.search(r"^- \*\*`%s`\*\*(.*?)(?=^- \*\*|\Z)" % re.escape(name), doc, re.M | re.S).group(1)
        arc, pri, nxt, thr = bullet("arc.md"), bullet("priorities.md"), bullet("next.md"), bullet("threads.md")
        self.assertEqual(int(re.search(r"`## Chains`.*?≤(\d+) lines", arc, re.S).group(1)), m.CHAINS_MAX_LINES)
        self.assertEqual(int(re.search(r"`## Moved since <date>`.*?≤(\d+)\)", arc, re.S).group(1)), m.MOVED_MAX_LINES)
        self.assertEqual(int(re.search(r"≤(\d+) rows", pri).group(1)), m.PRI_MAX_ROWS)
        slots = re.search(r"slot ∈ ([^;]+);", pri).group(1)
        self.assertEqual(tuple(re.findall(r"`([^`]+)`", slots)), m.SLOTS)
        self.assertEqual({int(x) for x in re.findall(r"≤(\d+) words", nxt)}, {m.NEXT_MAX_WORDS})
        self.assertEqual(len(re.findall(r"≤\d+ words", nxt)), 3)
        self.assertEqual(int(re.search(r"≤(\d+) lines", thr).group(1)), m.THREADS_MAX_LINES)
        self.assertEqual(tuple(re.findall(r"`([^`]+)`", re.search(r"tag ∈ ([^;]+);", thr).group(1))), m.TAGS)
        self.assertIn(re.search(r"table `([^`]+)`", pri).group(1), " | ".join(m.PRI_COLS).replace("next (who)", "next (who)"))
        self.assertEqual(re.search(r"table `([^`]+)`", pri).group(1), " | ".join(m.PRI_COLS))
        self.assertEqual(re.search(r"table `([^`]+)`", thr).group(1), " | ".join(m.THR_COLS))


class Week(unittest.TestCase):
    def lint_week(self, words):
        tmp = tempfile.mkdtemp(prefix="strat-week-")
        try:
            st = os.path.join(tmp, "agents/state")
            os.makedirs(st)
            for f in ("arc.md", "priorities.md", "threads.md"):
                shutil.copy(os.path.join(SEEDS, f), st)
            open(os.path.join(st, "next.md"), "w").write("updated 2026-10-26 06:00 CT\n- now · a b c\n- on deck · d e\n- week · %s\n" % " ".join(["w"] * words))
            return run(tmp, "lint")[1]
        finally:
            shutil.rmtree(tmp)

    def test_week_line_words(self):
        self.assertIn("'week' line has 11 words, max 10", self.lint_week(11))
        self.assertNotIn("next.md", self.lint_week(10))


BRIEF = "# Weekly hour — 2026-10-25\n**Last week** — x\n## Still want this?\n1. a\n## Reply\n`yes`\n## Decided\n%s\n## After\ntail\n"


class ApplyCheck(Fixture):
    rel = "agents/state/brief/2026-10-25-weekly.md"

    def check(self, *args):
        return run(self.repo, "lint", "--apply-check", self.rel, *args)

    def setUp(self):
        super().setUp()
        self.w(self.rel, BRIEF % "(empty until `apply`)")
        self.commit(ago(1), "brief")

    def test_unchanged_passes(self):
        self.assertEqual(self.check()[0], 0)

    def test_empty_decided_passes(self):
        self.w(self.rel, BRIEF % "")
        self.assertEqual(self.check(), (0, ""))

    def test_only_decided_changed_passes(self):
        self.w(self.rel, BRIEF % "2026-10-26 owner: \"yes\"\nmore")
        self.assertEqual(self.check(), (0, ""))

    def test_edit_elsewhere_fails_one_line(self):
        self.w(self.rel, (BRIEF % "ok").replace("1. a", "1. changed"))
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(len(out.strip().split("\n")), 1)
        self.assertIn("outside `## Decided`", out)

    def test_deleting_decided_heading_fails(self):
        self.w(self.rel, (BRIEF % "").replace("## Decided\n", ""))
        self.assertEqual(self.check()[0], 1)

    def test_base_rev(self):
        base = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.w(self.rel, (BRIEF % "x").replace("1. a", "1. b"))
        self.commit(ago(0), "edit")
        self.assertEqual(self.check()[0], 0)  # HEAD already has the edit
        self.assertEqual(self.check("--base", base)[0], 1)


if __name__ == "__main__":
    unittest.main()
