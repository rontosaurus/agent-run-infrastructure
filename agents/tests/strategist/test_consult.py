"""80-strategist-charter §2 "consulted on every change": the new reconcile triggers in row, handoff close and commit-push
(agents/lib/consult.sh), and the caller-is-the-strategist skip.   python3 -m unittest discover -s agents/tests/strategist -v"""
import os, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.normpath(os.path.join(HERE, "../../bin"))
GENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
OVERLORD = ("# x\n\n## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
            "| `20-a` | 20 | b | s | 10-27 | dispatched | — |\n\n## Ask the owner\n\n| # | asked | initiative | what | staged | answer |\n|---|---|---|---|---|---|\n"
            "| 1 | 2026-10-01 | 20-a | w | s | |\n\n## Watching\n")
SPEC = "# 20\n\nStatus: in progress 2026-10-01\n\n## Log\n\n- 2026-10-01 — first.\n"


def sh(args, env, cwd=None):
    return subprocess.run(args, capture_output=True, text=True, env=env, cwd=cwd)


class Consult(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="consult-")
        self.repo = os.path.join(self.d, "r")
        sh(["git", "init", "-q", "--bare", "-b", "main", os.path.join(self.d, "origin.git")], os.environ)
        sh(["git", "clone", "-q", os.path.join(self.d, "origin.git"), self.repo], os.environ)
        for rel, text in (("agents/state/overlord.md", OVERLORD), ("roadmap/specs/20-x.md", SPEC),
                          ("agents/state/handoffs/2026-10-29-1-a.md", "---\nid: 20-a\nstatus: open\n---\nwords\n")):
            os.makedirs(os.path.dirname(os.path.join(self.repo, rel)), exist_ok=True)
            open(os.path.join(self.repo, rel), "w").write(text)
        for d in ("bin", "lib"):   # row/handoff call $AGENTS_REPO/agents/bin/{status-lock,commit-push}: the real tools, untracked in the fixture
            os.symlink(os.path.normpath(os.path.join(BIN, "..", d)), os.path.join(self.repo, "agents", d))
        open(os.path.join(self.repo, ".git/info/exclude"), "a").write("agents/bin\nagents/lib\nagents/state/runs/\n")
        self.calls = os.path.join(self.d, "calls")
        rec = os.path.join(self.d, "rec")
        open(rec, "w").write('#!/bin/sh\necho "$*" >> %s\n' % self.calls)
        os.chmod(rec, 0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env = dict(env, **GENV, AGENTS_REPO=self.repo, STATUS_LOCK_FILE=os.path.join(self.d, ".lock"), CP_REMOTES="origin",
                        STRATEGIST_CONSULT_BIN=rec, AGENT_ROLE="interactive")
        g = lambda *a: sh(["git", "-C", self.repo, *a], self.env)
        g("checkout", "-q", "-b", "main"); g("add", "-A"); g("commit", "-qm", "seed"); g("push", "-q", "origin", "main")
        self.g = g

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def called(self):
        return open(self.calls).read() if os.path.exists(self.calls) else ""

    def cp(self, *paths, env=None):
        return sh([os.path.join(BIN, "commit-push"), "-C", self.repo, "-m", "edit", *paths], env or self.env)

    def test_row_add_consults_but_append_does_not(self):
        r = sh([os.path.join(BIN, "row"), "append", "20-a", "progress note"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.called(), "")
        r = sh([os.path.join(BIN, "row"), "add-initiative", "20-b", "20", "b.md", "sonnet", "10-29", "dispatched 22:00"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.called(), "--repo %s run reconcile --debounce 30 --origin attended --no-push --detach\n" % self.repo)
        r = sh([os.path.join(BIN, "row"), "add-ask", "2", "20-b", "what", "where"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.called().count("run reconcile"), 2)

    def test_handoff_close_consults(self):
        r = sh([os.path.join(BIN, "handoff"), "close", "agents/state/handoffs/2026-10-29-1-a.md"], self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("run reconcile --debounce 30", self.called())

    def test_commit_push_consults_only_for_a_log_bullet_without_its_status_line(self):
        p = os.path.join(self.repo, "roadmap/specs/20-x.md")
        open(p, "w").write(SPEC.replace("Status: in progress 2026-10-01", "Status: moved 2026-10-29") + "- 2026-10-29 — moved.\n")
        self.assertEqual(self.cp("roadmap/specs/20-x.md").returncode, 0)
        self.assertEqual(self.called(), "")   # rule 2 obeyed: Status and Log together -> nothing to hear
        open(p, "a").write("- 2026-10-29 — a later bullet, the line left alone.\n")
        r = self.cp("roadmap/specs/20-x.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("run reconcile", self.called())
        log = open(os.path.join(self.repo, "agents/state/runs/consult.log")).read()
        self.assertIn("commit-push: spec Log moved, Status not (b/roadmap/specs/20-x.md)", log)

    def test_a_non_spec_commit_does_not_consult(self):
        open(os.path.join(self.repo, "notes.md"), "w").write("- 2026-10-29 — a dated bullet outside the specs.\n")
        self.assertEqual(self.cp("notes.md").returncode, 0)
        self.assertEqual(self.called(), "")

    def test_the_strategist_never_consults_itself(self):
        env = dict(self.env, AGENT_ROLE="strategist")
        open(os.path.join(self.repo, "roadmap/specs/20-x.md"), "a").write("- 2026-10-29 — strategist-side bullet.\n")
        self.assertEqual(self.cp("roadmap/specs/20-x.md", env=env).returncode, 0)
        r = sh([os.path.join(BIN, "row"), "add-ask", "3", "20-a", "w", "s"], env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.called(), "")
        self.assertEqual(open(os.path.join(self.repo, "agents/state/runs/consult.log")).read().count("skipped (caller is the strategist)"), 2)


if __name__ == "__main__":
    unittest.main()
