"""strategist close / drop-watching / archive-ask commit their own overlord.md + status.log change (B1, 2026-10-26).
Temp repos only (a bare origin beside the clone); GIT_* is scrubbed so nothing reaches the real repo.
python3 -m unittest discover -s agents/tests/strategist -v"""
import os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "../../.."))
BIN = os.path.join(REPO, "agents/bin/strategist")
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "STRATEGIST_NO_COMMIT"}
OVERLORD = """# x

## Open initiatives

| id | spec | brief | model | dispatched | status | report |
|---|---|---|---|---|---|---|
| `40-x` | s | `b` | sonnet | d | MERGED | r |

## Recently closed

- old · 10-01 · done

## Ask the owner (A2 actions staged, decisions pending)

| # | asked | initiative | what | staged where | answer |
|---|---|---|---|---|---|
| 7 | 2026-10-20 | 40-x | do it | here | owner: "done, applied" |
| 8 | 2026-10-21 | 40-x | later | here | |

## Watching (events or conditions to check on next wake)

- DONE alpha thing 10-25
- DONE delta, waiting on x
- FIXED epsilon
- beta thing
  continues here
- gamma thing

## Notes to self
"""


def sh(cwd, *a, **kw):
    return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, env=dict(CLEAN, **kw))


class Commits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strat-commit-")
        self.origin, self.repo = os.path.join(self.tmp, "origin.git"), os.path.join(self.tmp, "r")
        sh(self.tmp, "git", "init", "-q", "--bare", self.origin)
        sh(self.tmp, "git", "clone", "-q", self.origin, self.repo)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            sh(self.repo, "git", "config", k, v)
        os.makedirs(os.path.join(self.repo, "agents/bin"))
        os.makedirs(os.path.join(self.repo, "agents/state"))
        for t in ("commit-push", "status-lock"):
            shutil.copy(os.path.join(REPO, "agents/bin", t), os.path.join(self.repo, "agents/bin", t))
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write(OVERLORD)
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "seed")
        sh(self.repo, "git", "push", "-q", "origin", "HEAD")
        self.env = dict(STATUS_LOCK_FILE=os.path.join(self.tmp, "lock"), CP_REMOTES="origin")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def strat(self, *args):
        r = sh(self.repo, sys.executable, BIN, "--repo", self.repo, "--now", "2026-10-26T10:00:00", *args, **self.env)
        return r.returncode, r.stdout + r.stderr

    def subject(self):
        return sh(self.repo, "git", "log", "-1", "--format=%s").stdout.strip()

    def files(self, rev="HEAD"):
        return sorted(sh(self.repo, "git", "show", "--name-only", "--format=", rev).stdout.split())

    def read(self, rel):
        return open(os.path.join(self.repo, rel)).read()

    def test_close_commits_and_pushes(self):
        rc, out = self.strat("close", "40-x", "--outcome", "merged", "--evidence", "report and verify", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.subject().startswith("status: 40-x · open → closed · report and verify"), self.subject())
        self.assertEqual(self.files(), ["agents/state/overlord.md", "agents/state/status.log"])
        self.assertEqual(sh(self.repo, "git", "status", "--porcelain").stdout.strip(), "")
        self.assertEqual(sh(self.repo, "git", "rev-parse", "HEAD").stdout, sh(self.origin, "git", "rev-parse", "HEAD").stdout)
        self.assertIn("- 40-x · 10-26 · merged", self.read("agents/state/overlord.md"))

    def test_close_commits_only_its_paths(self):
        open(os.path.join(self.repo, "agents/state/other.md"), "w").write("someone else's\n")
        sh(self.repo, "git", "add", "agents/state/other.md")
        rc, out = self.strat("close", "40-x", "--outcome", "merged", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["agents/state/overlord.md", "agents/state/status.log"])
        self.assertIn("other.md", sh(self.repo, "git", "status", "--porcelain").stdout)

    def test_push_failure_keeps_the_commit_and_reports(self):
        sh(self.repo, "git", "remote", "set-url", "origin", os.path.join(self.tmp, "nowhere.git"))
        rc, out = self.strat("close", "40-x", "--outcome", "merged", "--evidence", "e", "--rule", "routine")
        self.assertNotEqual(rc, 0)
        self.assertIn("commit-push failed", out)
        self.assertNotIn("- 40-x ·", sh(self.repo, "git", "show", "HEAD~1:agents/state/overlord.md").stdout)   # the change is not reverted:
        self.assertIn("- 40-x · 10-26", self.read("agents/state/overlord.md"))

    def test_dirty_overlord_refuses(self):
        with open(os.path.join(self.repo, "agents/state/overlord.md"), "a") as f:
            f.write("half edit\n")
        rc, out = self.strat("close", "40-x", "--outcome", "m", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 1)
        self.assertIn("already dirty", out)
        self.assertEqual(self.subject(), "seed")

    def test_unknown_row_changes_nothing(self):
        rc, out = self.strat("close", "nope", "--outcome", "m", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subject(), "seed")
        self.assertEqual(sh(self.repo, "git", "status", "--porcelain").stdout.strip(), "")

    def test_headless_flag_leaves_the_commit_to_the_wrapper(self):
        self.env["STRATEGIST_NO_COMMIT"] = "1"
        rc, out = self.strat("close", "40-x", "--outcome", "m", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.subject(), "seed")
        self.assertIn("M agents/state/overlord.md", sh(self.repo, "git", "status", "--porcelain").stdout.replace(" M", "M"))

    def test_drop_watching_archives_the_bullet_and_commits(self):
        rc, out = self.strat("drop-watching", "alpha thing", "--evidence", "DONE 10-25", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["agents/state/archive/watching-2026-10.md", "agents/state/overlord.md", "agents/state/status.log"])
        self.assertNotIn("alpha thing", self.read("agents/state/overlord.md"))
        self.assertIn("- DONE alpha thing 10-25", self.read("agents/state/archive/watching-2026-10.md"))
        self.assertIn("- beta thing", self.read("agents/state/overlord.md"))

    def test_drop_watching_multiline_is_not_routine_and_match_must_be_unique(self):
        rc, out = self.strat("drop-watching", "beta thing", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 1)
        self.assertIn("never routine", out)
        rc, out = self.strat("drop-watching", "thing", "--evidence", "e", "--rule", "override")
        self.assertEqual(rc, 1)
        self.assertIn("3 Watching bullets", out)
        self.assertEqual(self.subject(), "seed")
        rc, out = self.strat("drop-watching", "beta thing", "--evidence", "e", "--rule", "override")
        self.assertEqual(rc, 0, out)
        self.assertIn("continues here", self.read("agents/state/archive/watching-2026-10.md"))
        self.assertNotIn("continues here", self.read("agents/state/overlord.md"))

    def test_routine_drop_must_lead_with_done_and_carry_no_open_word(self):
        for m in ("gamma thing", "delta"):   # does not lead with DONE / leads with DONE but has an open word
            rc, out = self.strat("drop-watching", m, "--evidence", "e", "--rule", "routine")
            self.assertEqual(rc, 1, out)
            self.assertIn("leads with DONE", out)
            self.assertEqual(self.subject(), "seed")
        rc, out = self.strat("drop-watching", "delta", "--evidence", "e", "--rule", "override")   # override keeps today's behaviour
        self.assertEqual(rc, 0, out)
        rc, out = self.strat("drop-watching", "epsilon", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 0, out)

    def test_locked_reentry_refuses_a_dirty_overlord(self):   # an edit landing between the outer check and the lock
        self.env["STRATEGIST_LOCKED"] = "1"
        with open(os.path.join(self.repo, "agents/state/overlord.md"), "a") as f:
            f.write("late edit\n")
        rc, out = self.strat("close", "40-x", "--outcome", "m", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 1)
        self.assertIn("already dirty", out)
        self.assertEqual(self.subject(), "seed")
        sh(self.repo, "git", "checkout", "--", "agents/state/overlord.md")
        rc, out = self.strat("close", "40-x", "--outcome", "m", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.subject().startswith("status: 40-x"))

    def test_archive_ask_moves_the_row_verbatim(self):
        rc, out = self.strat("archive-ask", "7", "--evidence", "answered", "--rule", "routine")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["agents/state/archive/asks-2026-10.md", "agents/state/overlord.md", "agents/state/status.log"])
        self.assertNotIn("| 7 |", self.read("agents/state/overlord.md"))
        self.assertIn('| 7 | 2026-10-20 | 40-x | do it | here | owner: "done, applied" |', self.read("agents/state/archive/asks-2026-10.md"))
        self.assertTrue(self.subject().startswith("status: #7 · ask → archived"), self.subject())

    def test_archive_ask_refuses_an_unanswered_row(self):
        rc, out = self.strat("archive-ask", "8", "--evidence", "e", "--rule", "override")
        self.assertEqual(rc, 1)
        self.assertIn("no answer", out)
        rc, out = self.strat("archive-ask", "8", "--evidence", "e", "--rule", "routine")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subject(), "seed")

    def test_archive_ask_closes_an_unanswered_row_on_owners_words(self):   # the weekly's `close #8`: nobody could record the words in the cell (ask #63, 10-28)
        rc, out = self.strat("archive-ask", "8", "--evidence", "weekly: close #8", "--rule", 'owner:"close 8 | not wanted"')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["agents/state/archive/asks-2026-10.md", "agents/state/overlord.md", "agents/state/status.log"])
        self.assertNotIn("| 8 |", self.read("agents/state/overlord.md"))
        self.assertIn('| 8 | 2026-10-21 | 40-x | later | here | owner: "close 8 / not wanted" (recorded at archive) |', self.read("agents/state/archive/asks-2026-10.md"))
        self.assertIn('\tthe owner:"close 8 | not wanted"\n', self.read("agents/state/status.log"))
        self.assertIn("| 7 |", self.read("agents/state/overlord.md"))   # the other ask is untouched

    def test_archive_ask_on_owners_words_leaves_a_filled_answer_verbatim(self):
        rc, out = self.strat("archive-ask", "7", "--evidence", "e", "--rule", 'owner:"yes close it"')
        self.assertEqual(rc, 0, out)
        self.assertIn('| 7 | 2026-10-20 | 40-x | do it | here | owner: "done, applied" |\n', self.read("agents/state/archive/asks-2026-10.md"))


if __name__ == "__main__":
    unittest.main()
