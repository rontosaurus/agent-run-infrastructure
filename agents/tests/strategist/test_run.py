"""Tests for the run wrapper's hardening (80-status-owner r2): one writer, dirty/pull/raced skips, owned-path commits, loud failure,
the permission scope, and the status lock.   python3 -m unittest discover -s agents/tests/strategist -v"""
import json, os, subprocess, sys, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import BIN, REPO, Fixture, ago, run  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OVERLORD = ("# Overlord state\n\n## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
            "| `a-done` | 40 | b | sonnet | 2026-10-01 | **MERGED** r1 | - |\n\n## Recently closed\n\n- old · 10-01 · MERGED\n\n## Watching\n- plain\n")


class Run(Fixture):
    def setUp(self):
        super().setUp()
        os.environ["STRATEGIST_NO_DEFER"] = "1"
        os.environ["CLAUDE_BIN"] = os.path.join(HERE, "fake_claude.py")
        os.environ["STRAT_BIN"] = BIN
        os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        os.chmod(os.path.join(HERE, "fake_claude.py"), 0o755)
        self.w("agents/state/overlord.md", OVERLORD)
        self.w("agents/state/other.md", "not the strategist's\n")
        self.commit(ago(1), "seed")
        self.state = os.path.join(self.repo, "agents/state")

    def go(self, *args, action="nothing"):
        os.environ["FAKE_ACTION"] = action
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", "reconcile", "--origin", "attended"] + list(args), capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def ledger(self):
        f = os.path.join(self.state, "costs.tsv")
        return open(f).read() if os.path.exists(f) else ""

    def health(self):
        return json.load(open(os.path.join(self.state, "strategist.json")))

    def test_success_commits_only_owned_paths(self):
        self.w("agents/state/other.md", "someone's half edit\n")  # not owned: must stay dirty, uncommitted
        rc, out = self.go(action="close")
        self.assertEqual(rc, 0, out)
        names = subprocess.run(["git", "-C", self.repo, "show", "--name-only", "--format=", "HEAD"], capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(names), ["agents/state/overlord.md", "agents/state/status.log"])
        self.assertIn("agents/state/other.md", subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)
        h = self.health()
        self.assertEqual((h["last_rc"], h["mode"]), (0, "reconcile"))
        self.assertTrue(h["last_ok"])

    def test_dropped_watching_line_logged_with_prefix_is_accounted_for(self):
        rc, out = self.go(action="watching")  # the false "raced" of the 10-25 rehearsal
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.health()["last_rc"], 0)

    def test_dirty_overlord_skips(self):
        self.w("agents/state/overlord.md", OVERLORD + "- mid-edit\n")
        rc, out = self.go(action="close")
        self.assertEqual(rc, 0)
        self.assertIn("skipped: dirty", out)
        self.assertIn("skipped-dirty", self.ledger())
        self.assertIn("skipped: dirty", open(os.path.join(self.state, "status.log")).read())
        self.assertIn("mid-edit", open(os.path.join(self.state, "overlord.md")).read())  # left alone
        self.assertEqual(subprocess.run(["git", "-C", self.repo, "log", "--oneline"], capture_output=True, text=True).stdout.count("\n"), 1)

    def test_failed_pull_skips(self):
        subprocess.run(["git", "-C", self.repo, "branch", "-M", "main"], check=True)
        subprocess.run(["git", "-C", self.repo, "remote", "add", "origin", "/nonexistent/repo.git"], check=True)
        rc, out = self.go(action="close")
        self.assertEqual(rc, 0)
        self.assertIn("skipped: pull", out)
        self.assertIn("skipped-pull", self.ledger())
        self.assertIn("skipped: pull", open(os.path.join(self.state, "status.log")).read())
        self.assertIn("a-done", open(os.path.join(self.state, "overlord.md")).read().split("## Recently closed")[0])  # the run never started

    def test_raced_edit_is_not_committed(self):
        rc, out = self.go(action="foreign")
        self.assertEqual(rc, 1, out)
        self.assertIn("skipped: raced", out)
        self.assertIn("skipped-raced", self.ledger())
        self.assertIn("raced", open(os.path.join(self.state, "status-requests.md")).read())
        self.assertIn("somebody else's progress line", open(os.path.join(self.state, "overlord.md")).read())  # edits left in the tree
        self.assertEqual(subprocess.run(["git", "-C", self.repo, "log", "--oneline"], capture_output=True, text=True).stdout.count("\n"), 1)
        # and the next run refuses to start on top of them
        rc, out = self.go(action="close")
        self.assertIn("skipped: dirty", out)

    def test_no_result_event_is_loud(self):
        rc, out = self.go(action="noresult")
        self.assertEqual(rc, 1, out)
        h = self.health()
        self.assertEqual(h["last_rc"], 1)
        self.assertIsNone(h["last_ok"])

    def test_two_concurrent_runs_one_skips_locked(self):
        env = dict(os.environ, STRATEGIST_DRY_HOLD="3")
        cmd = [sys.executable, BIN, "--repo", self.repo, "run", "reconcile", "--origin", "attended", "--dry"]
        first = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, text=True)
        time.sleep(1)
        second = subprocess.run(cmd, capture_output=True, text=True)
        out1 = first.communicate()[0]
        self.assertIn("skipped: locked", second.stdout + second.stderr)
        self.assertNotIn("skipped: locked", out1)
        self.assertIn("--max-turns 20", out1)

    def test_status_lock_helper_blocks_then_99(self):
        lock = os.path.join(self.tmp, "l")
        env = dict(os.environ, STATUS_LOCK_FILE=lock)
        bl = os.path.join(REPO, "agents/bin/status-lock")
        h = subprocess.Popen([bl, "sleep", "3"], env=env)
        time.sleep(0.7)
        self.assertEqual(subprocess.run([bl, "-w", "1", "true"], env=env).returncode, 99)
        h.wait()
        self.assertEqual(subprocess.run([bl, "-w", "1", "true"], env=env).returncode, 0)

    def test_scope_flags(self):
        for mode, push in (("reconcile", False), ("attended", False), ("daily", True), ("weekly", True)):
            out = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", mode, "--origin", "attended", "--dry"], capture_output=True, text=True).stdout
            self.assertIn("--permission-mode dontAsk", out)
            self.assertNotIn("dangerously", out)
            for d in ("Edit(/agents/state/ceiling.json)", "Write(/agents/state/briefs/**)", "Edit(/agents/state/carry/**)", "Edit(/agents/state/sessions/**)",
                      "Edit(/agents/state/prompts/**)", "Edit(/agents/state/strategist.json)", "Bash(kubectl get secret*)", "Bash(*--output*)"):
                self.assertIn(d, out)
            allow, deny = out.split("--allowedTools")[1].split("--disallowedTools")
            self.assertEqual("Bash(agents/bin/push *)" in allow, push, mode)
            self.assertEqual("Bash(agents/bin/push*)" in deny, not push, mode)
            for w in ("Bash(cd *)", "Bash(echo *)", "Bash(awk *)", "Bash(sort*)", "Bash(cut *)", "Bash(sed -n *)"):
                self.assertIn(w, allow)
        out = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", "reconcile", "--origin", "attended", "--dry"], capture_output=True, text=True).stdout
        self.assertIn("--max-turns 20", out); self.assertIn("--max-budget-usd 1.5", out)

    def test_detach_returns_at_once(self):
        os.environ["FAKE_ACTION"] = "nothing"
        t0 = time.time()
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", "reconcile", "--origin", "attended", "--detach"], capture_output=True, text=True)
        self.assertLess(time.time() - t0, 3)
        self.assertIn("launched detached", r.stdout)
        time.sleep(2)  # let the child finish before tearDown removes the tree


class Push(unittest.TestCase):
    def test_budget_defers_and_alerts_are_exempt(self):
        import tempfile
        d = tempfile.mkdtemp()
        env = dict(os.environ, PUSH_STATE_DIR=d, PUSH_BUDGET="0", PUSH_COSTS_FILE=os.path.join(d, "costs.tsv"), KUBECONFIG="/nonexistent",
                   # hermetic since the hub step: dead local ports + fake tokens, so the alerts leg can never reach the real hub or HA
                   AGENTS_TEST="1", NTFY_URL="http://127.0.0.1:9", NTFY_TEST_TOKEN="tk_" + "A" * 29, NTFY_RETRY_SLEEP="0", NOTIFY_HA_URL="http://127.0.0.1:9", NOTIFY_HA_TOKEN="fake")
        p = os.path.join(REPO, "agents/bin/push")
        r = subprocess.run([p, "title", "msg"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("over the daily budget", r.stdout)
        self.assertIn("title — msg", open(os.path.join(d, "push-deferred.md")).read())
        r = subprocess.run([p, "--channel", "alerts", "t2", "m2"], env=env, capture_output=True, text=True)  # exempt: tries to send (and fails: both are dead local ports)
        self.assertNotIn("over the daily budget", r.stdout)
        self.assertNotIn("t2", open(os.path.join(d, "push-deferred.md")).read())


if __name__ == "__main__":
    unittest.main()
