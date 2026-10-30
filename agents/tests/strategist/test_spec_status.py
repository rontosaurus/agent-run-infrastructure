"""`strategist spec-status` (80-review13, the owner 2026-10-28: "we should always be keeping spec up to date; that is part of the strategists
responsibilities"): the ONE spec edit the strategist makes - the single `Status:` line and one dated Log bullet, nothing else.
python3 -m unittest discover -s agents/tests/strategist -v"""
import difflib, hashlib, os, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import BIN, REPO, Fixture, ago, run  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = "roadmap/specs/30-identity-selfhost.md"
NEW_STATUS = "**2026-10-28 - optout MERGED 10-25; Photos backup-off still the owner's.**"
LOG = "Status line brought to the truth."
EV = "agents/state/overlord.md"   # evidence must name a real file, commit or status.log row: this file is in every fixture repo
TODAY = "2026-10-28"
NOW = "2026-10-28T21:00:00"

# a newest-first Log (the common shape) in the middle of the file, a section after it, an indented continuation line, a fenced fake heading
NEWEST_FIRST = """# Spec 30 - fixture

Status: **2026-10-25 - optout ready to merge.** *(Earlier status follows.)*

## Goal

Words with  odd   spacing, a tab\there, and a trailing space \n
## Log

- 2026-10-25 - **newer entry.** body
  continued line, indented
- 2026-09-29 - **older entry.**
- 2026-07-12 - **oldest entry.**

## Done when

```
## Log
- 2026-01-01 - not a real log, it is inside a fence
```
last words
"""

# an oldest-first Log at the end of the file with trailing blank lines
OLDEST_FIRST = """# Spec 42 - fixture

Status: **2026-10-25 LIVE.**

## Steps

1. one

## Log

- 2026-09-17 - created.
- 2026-09-18 - first fetch.
  second line of it
- 2026-10-25 - live.

"""


def diff_lines(old, new):
    """(removed, added) lines of a unified diff, headers dropped."""
    d = [l for l in difflib.unified_diff(old.split("\n"), new.split("\n"), lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
    return [l[1:] for l in d if l[0] == "-"], [l[1:] for l in d if l[0] == "+"]


class SpecStatus(Fixture):
    def setUp(self):
        super().setUp()
        self.w(SPEC, NEWEST_FIRST)
        self.commit(ago(2), "seed")

    def spec(self, rel=SPEC):
        return open(os.path.join(self.repo, rel), newline="").read()

    def ss(self, *args, id_="30", **kw):
        a = ["--now", NOW, "spec-status", id_] + list(args)
        return run(self.repo, *a)

    def good(self, id_="30"):
        return self.ss("--status", NEW_STATUS, "--log", LOG, "--evidence", EV, id_=id_)

    def test_status_rewritten_and_log_bullet_added_nothing_else_changed(self):
        before = self.spec()
        rc, out = self.good()
        self.assertEqual(rc, 0, out)
        after = self.spec()
        removed, added = diff_lines(before, after)
        self.assertEqual(removed, ["Status: **2026-10-25 - optout ready to merge.** *(Earlier status follows.)*"])
        self.assertEqual(added, ["Status: " + NEW_STATUS, "- %s (strategist reconcile) — %s Evidence: %s" % (TODAY, LOG, EV)])
        # the byte compare: rebuild the file from `before` with exactly the two edits and demand equality
        want = before.replace("Status: **2026-10-25 - optout ready to merge.** *(Earlier status follows.)*", "Status: " + NEW_STATUS)
        want = want.replace("- 2026-10-25 - **newer entry.** body", "- %s (strategist reconcile) — %s Evidence: %s\n- 2026-10-25 - **newer entry.** body" % (TODAY, LOG, EV))
        self.assertEqual(after, want)
        self.assertEqual(after.count("\n"), before.count("\n") + 1)   # one line added, none removed, trailing newline kept

    def test_newest_first_log_gets_the_bullet_at_the_top_oldest_first_at_the_end(self):
        self.good()
        ls = self.spec().split("\n")
        i = ls.index("## Log")
        self.assertTrue(ls[i + 2].startswith("- %s (strategist reconcile)" % TODAY), ls[i:i + 4])   # blank line, then the new bullet
        self.assertTrue(ls[i + 3].startswith("- 2026-10-25"))
        self.w("roadmap/specs/42-offline-library.md", OLDEST_FIRST)
        self.commit(ago(0), "second spec")
        rc, out = self.good("42")
        self.assertEqual(rc, 0, out)
        t = self.spec("roadmap/specs/42-offline-library.md")
        want = OLDEST_FIRST.replace("Status: **2026-10-25 LIVE.**", "Status: " + NEW_STATUS)
        self.assertEqual(t, want.replace("  second line of it\n- 2026-10-25 - live.\n",
                                         "  second line of it\n- 2026-10-25 - live.\n- %s (strategist reconcile) — %s Evidence: %s\n" % (TODAY, LOG, EV)))
        self.assertTrue(t.endswith("\n\n"))   # the trailing blank line stays the file's last

    def test_a_log_appended_to_at_both_ends_follows_where_its_newest_entry_is(self):
        mixed = OLDEST_FIRST.replace("- 2026-09-17 - created.\n- 2026-09-18 - first fetch.\n  second line of it\n- 2026-10-25 - live.\n",
                                     "- 2026-10-25 - head, newest.\n- 2026-10-20 - second.\n- 2026-08-02 - tail.\n- 2026-08-01 - older tail.\n")
        self.w("roadmap/specs/60-records.md", mixed)
        self.commit(ago(0), "mixed")
        rc, out = self.good("60")   # spec 60's real shape: the newest entry leads, an older run trails
        self.assertEqual(rc, 0, out)
        ls = self.spec("roadmap/specs/60-records.md").split("\n")
        self.assertTrue(ls[ls.index("## Log") + 2].startswith("- %s (strategist reconcile)" % TODAY))
        self.assertEqual(ls[ls.index("## Log") + 3], "- 2026-10-25 - head, newest.")

    def test_a_heading_inside_a_code_fence_is_not_the_log(self):
        self.good()
        t = self.spec()
        self.assertIn("```\n## Log\n- 2026-01-01 - not a real log, it is inside a fence\n```", t)   # untouched
        self.assertEqual(t.count("(strategist reconcile)"), 1)

    def test_refused_on_two_status_lines(self):
        two = NEWEST_FIRST.replace("## Goal", "Status: **an older stacked line**\n\n## Goal")
        self.w(SPEC, two)
        self.commit(ago(1), "two")
        rc, out = self.good()
        self.assertEqual(rc, 1)
        self.assertEqual(self.spec(), two)
        self.assertEqual(open(os.path.join(self.repo, "agents/state/status.log")).read() if os.path.exists(os.path.join(self.repo, "agents/state/status.log")) else "", "")

    def test_refused_when_there_is_no_status_line(self):
        none = NEWEST_FIRST.replace("Status:", "State:")
        self.w(SPEC, none)
        self.commit(ago(1), "none")
        rc, out = self.good()
        self.assertEqual(rc, 1)
        self.assertEqual(self.spec(), none)

    def test_refused_without_evidence(self):
        before = self.spec()
        rc, out = self.ss("--status", NEW_STATUS, "--log", LOG)
        self.assertEqual(rc, 2)
        self.assertEqual(self.spec(), before)
        for blank in ("", "   "):
            rc, out = self.ss("--status", NEW_STATUS, "--log", LOG, "--evidence", blank)
            self.assertEqual(rc, 2, out)
            self.assertEqual(self.spec(), before)

    def test_refused_without_status_or_log(self):
        before = self.spec()
        self.assertEqual(self.ss("--log", LOG, "--evidence", EV)[0], 2)
        self.assertEqual(self.ss("--status", NEW_STATUS, "--evidence", EV)[0], 2)
        self.assertEqual(self.ss("--status", " ", "--log", LOG, "--evidence", EV)[0], 2)
        self.assertEqual(self.spec(), before)

    def test_refused_without_a_log_section(self):
        nolog = NEWEST_FIRST.replace("## Log", "## Changes")
        self.w(SPEC, nolog)
        self.commit(ago(1), "nolog")
        rc, out = self.good()
        self.assertEqual(rc, 1)
        self.assertEqual(self.spec(), nolog)

    def test_multi_line_text_and_pre_dated_log_are_refused(self):
        before = self.spec()
        for status, log in (("a\nb", LOG), (NEW_STATUS, "two\nlines"), (NEW_STATUS, "2026-10-28 already dated"), (NEW_STATUS, "- starts as a bullet")):
            rc, out = self.ss("--status", status, "--log", log, "--evidence", EV)
            self.assertEqual(rc, 2, (status, log))
            self.assertEqual(self.spec(), before)

    def test_an_unchanged_status_line_is_refused(self):
        rc, out = self.ss("--status", "**2026-10-25 - optout ready to merge.** *(Earlier status follows.)*", "--log", LOG, "--evidence", EV)
        self.assertEqual(rc, 1)
        self.assertEqual(self.spec(), NEWEST_FIRST)

    def test_leading_status_word_is_not_doubled(self):
        rc, out = self.ss("--status", "Status: " + NEW_STATUS, "--log", LOG, "--evidence", EV)
        self.assertEqual(rc, 0, out)
        self.assertIn("\nStatus: " + NEW_STATUS + "\n", self.spec())
        self.assertNotIn("Status: Status:", self.spec())

    def test_the_id_must_name_exactly_one_spec(self):
        self.w("roadmap/specs/30-log.md", "# overflow\n\nStatus: x\n\n## Log\n")
        for bad in ("99", "30-log", "3", "../x", "30-nope", "roadmap/specs/30-identity-selfhost.md"):
            before = self.spec()
            rc, out = self.good(bad)
            self.assertNotEqual(rc, 0, bad)
            self.assertEqual(self.spec(), before)
        rc, out = self.good("30")   # the NN-log.md overflow beside it does not make "30" ambiguous
        self.assertEqual(rc, 0, out)
        self.assertEqual(open(os.path.join(self.repo, "roadmap/specs/30-log.md")).read(), "# overflow\n\nStatus: x\n\n## Log\n")
        self.commit(ago(0), "first rewrite")
        rc, out = self.ss("--status", "second text", "--log", LOG, "--evidence", EV, id_="30-identity-selfhost")   # an exact stem works too
        self.assertEqual(rc, 0, out)
        self.assertIn("\nStatus: second text\n", self.spec())

    def test_a_dirty_spec_is_refused(self):
        with open(os.path.join(self.repo, SPEC), "a") as f:
            f.write("someone's half edit\n")
        mid = self.spec()
        rc, out = self.good()
        self.assertEqual(rc, 1)
        self.assertEqual(self.spec(), mid)

    def test_a_status_log_row_accounts_for_it_and_lint_accepts_the_rule(self):
        rc, out = self.good()
        self.assertEqual(rc, 0, out)
        rows = open(os.path.join(self.repo, "agents/state/status.log")).read().strip().split("\n")
        f = rows[-1].split("\t")
        self.assertEqual(len(f), 6)
        self.assertEqual((f[1], f[2], f[3], f[5]), ("spec 30-identity-selfhost", "status line", "rewritten", "routine"))
        self.assertEqual(f[4], EV + " · sha256:" + hashlib.sha256(open(os.path.join(self.repo, SPEC), "rb").read()).hexdigest())   # the file exactly as spec-status wrote it
        self.assertIn("status: spec 30-identity-selfhost · status line → rewritten · " + EV, out)
        self.assertNotIn("status.log", run(self.repo, "lint")[1])   # lint's status.log check (6 fields, rule routine|override|owner:…|skip) has nothing to say about the row

    def test_long_status_gets_the_200_char_note_but_is_written(self):
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "--now", NOW, "spec-status", "30", "--status", "x" * 260, "--log", LOG, "--evidence", EV],
                           capture_output=True, text=True, env=dict(os.environ, STRATEGIST_NO_COMMIT="1"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first 200", r.stderr)
        self.assertIn("Status: " + "x" * 260, self.spec())

    def test_help_prints_usage_and_touches_nothing(self):
        before = self.spec()
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "spec-status", "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--evidence", r.stdout)
        self.assertEqual(self.spec(), before)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/status.log")))

    def test_the_real_specs_are_judged_by_the_same_rule(self):
        """On the repo's own specs: the four that need a rewrite have exactly one Status line; spec 40's stacked block (11 lines) is refused, never half-edited."""
        m = {}
        for f in sorted(os.listdir(os.path.join(REPO, "roadmap/specs"))):
            if f.endswith(".md") and not f.endswith("-log.md"):
                m[f[:2]] = sum(1 for l in open(os.path.join(REPO, "roadmap/specs", f)).read().split("\n") if l.startswith("Status:"))
        for n in ("30", "50", "60", "70"):
            self.assertEqual(m[n], 1, n)
        self.assertGreater(m["40"], 1)


class Evidence(Fixture):
    """`--evidence` must name something that exists: a file inside the repo, a commit git resolves, or a status.log row (security read, finding 6)."""
    def setUp(self):
        super().setUp()
        self.w(SPEC, NEWEST_FIRST)
        self.w("agents/state/status.log", "ts\trow\tfrom\tto\tevidence\trule\n2026-10-28T20:04:50-0500\t#36\task\tarchived\te\troutine\n")
        self.commit(ago(2), "seed")
        self.sha = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def spec(self):
        return open(os.path.join(self.repo, SPEC), newline="").read()

    def with_ev(self, ev):
        return run(self.repo, "--now", NOW, "spec-status", "30", "--status", NEW_STATUS, "--log", LOG, "--evidence", ev)

    def accepted(self, ev):
        rc, out = self.with_ev(ev)
        self.assertEqual(rc, 0, (ev, out))
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "--", SPEC], check=True)   # back to the seed for the next form
        subprocess.run(["git", "-C", self.repo, "clean", "-qf", "--", "agents/state/status.log"], capture_output=True)

    def refused(self, ev):
        before = self.spec()
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "--now", NOW, "spec-status", "30", "--status", NEW_STATUS, "--log", LOG, "--evidence", ev],
                           capture_output=True, text=True, env=dict(os.environ, STRATEGIST_NO_COMMIT="1"))
        self.assertEqual(r.returncode, 1, (ev, r.stdout, r.stderr))
        for form in ("existing file path", "commit sha", "status.log row id"):
            self.assertIn(form, r.stderr)   # the message names the three forms
        self.assertEqual(self.spec(), before, ev)

    def test_a_file_inside_the_repo_is_evidence(self):
        self.accepted("agents/state/overlord.md")
        self.accepted("see roadmap/specs/30-identity-selfhost.md, which says so")   # prose around one real reference is fine
        self.accepted("path:agents/state/overlord.md.")

    def test_a_commit_git_resolves_is_evidence_full_or_abbreviated(self):
        self.accepted(self.sha)
        self.accepted(self.sha[:7])
        self.accepted("commit " + self.sha[:12] + ";")

    def test_a_status_log_row_id_is_evidence(self):
        self.accepted("2026-10-28T20:04:50-0500")
        self.accepted("status.log 2026-10-28T20:04:50-0500")
        self.accepted("2026-10-28T20:04")   # the minute is enough to name the row

    def test_prose_alone_is_refused(self):
        self.refused("it is obviously true")
        self.refused("trust me, I read it")

    def test_a_missing_file_or_directory_or_dotdot_or_absolute_path_is_refused(self):
        self.refused("agents/state/nonexistent.md")
        self.refused("agents")   # a directory proves nothing
        self.refused("roadmap/specs/../../agents/state/overlord.md")
        self.refused("../r/agents/state/overlord.md")
        self.refused("/etc/hostname")
        self.refused(os.path.join(self.repo, "agents/state/overlord.md"))   # absolute, even inside the repo
        self.refused(".git/HEAD")

    def test_a_symlink_out_of_the_repo_is_refused(self):
        os.symlink("/etc/hostname", os.path.join(self.repo, "escape.txt"))
        self.refused("escape.txt")

    def test_an_unknown_or_ref_style_commit_is_refused(self):
        self.refused("deadbeefdeadbeef")
        self.refused("HEAD")
        self.refused("master")
        self.refused("abc1234")

    def test_a_status_log_timestamp_that_is_not_in_the_log_is_refused(self):
        self.refused("2026-10-28T20:05:50-0500")
        self.refused("2026-10-28T20:05")
        self.refused("2026-10-28")   # a date is not a row id


class Commit(unittest.TestCase):
    """The committing path (no STRATEGIST_NO_COMMIT): lock, status.log row, commit-push of exactly the spec + status.log, pushed."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strat-spec-")
        self.origin, self.repo = os.path.join(self.tmp, "origin.git"), os.path.join(self.tmp, "r")
        self.clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "STRATEGIST_NO_COMMIT"}
        self.sh(self.tmp, "git", "init", "-q", "--bare", self.origin)
        self.sh(self.tmp, "git", "clone", "-q", self.origin, self.repo)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            self.sh(self.repo, "git", "config", k, v)
        os.makedirs(os.path.join(self.repo, "agents/bin"))
        os.makedirs(os.path.join(self.repo, "agents/state"))
        os.makedirs(os.path.join(self.repo, "roadmap/specs"))
        for t in ("commit-push", "status-lock"):
            shutil.copy(os.path.join(REPO, "agents/bin", t), os.path.join(self.repo, "agents/bin", t))
        open(os.path.join(self.repo, SPEC), "w").write(NEWEST_FIRST)
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write("# x\n")
        self.sh(self.repo, "git", "add", "-A")
        self.sh(self.repo, "git", "commit", "-qm", "seed")
        self.sh(self.repo, "git", "push", "-q", "origin", "HEAD")
        self.env = dict(STATUS_LOCK_FILE=os.path.join(self.tmp, "lock"), CP_REMOTES="origin")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sh(self, cwd, *a, **kw):
        return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, env=dict(self.clean, **kw))

    def ss(self, *extra):
        r = self.sh(self.repo, sys.executable, BIN, "--repo", self.repo, "--now", NOW, "spec-status", "30", "--status", NEW_STATUS, "--log", LOG, "--evidence", EV, *extra, **self.env)
        return r.returncode, r.stdout + r.stderr

    def files(self):
        return sorted(self.sh(self.repo, "git", "show", "--name-only", "--format=", "HEAD").stdout.split())

    def test_commits_the_spec_and_status_log_by_path_and_pushes(self):
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write("# x\nsomeone else's half edit\n")   # dirty, not ours, must stay dirty
        rc, out = self.ss()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["agents/state/status.log", SPEC])
        subject = self.sh(self.repo, "git", "log", "-1", "--format=%s").stdout.strip()
        self.assertEqual(subject, "status: spec 30-identity-selfhost · status line → rewritten · " + EV)
        self.assertIn("agents/state/overlord.md", self.sh(self.repo, "git", "status", "--porcelain").stdout)
        self.assertEqual(self.sh(self.repo, "git", "rev-parse", "HEAD").stdout, self.sh(self.origin, "git", "rev-parse", "HEAD").stdout)
        self.assertIn("Status: " + NEW_STATUS, open(os.path.join(self.repo, SPEC)).read())

    def test_a_refusal_commits_and_logs_nothing(self):
        open(os.path.join(self.repo, SPEC), "a").write("Status: a stray second line\n")
        self.sh(self.repo, "git", "commit", "-qam", "stray")
        head = self.sh(self.repo, "git", "rev-parse", "HEAD").stdout
        rc, out = self.ss()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.sh(self.repo, "git", "rev-parse", "HEAD").stdout, head)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/status.log")))
        self.assertEqual(self.sh(self.repo, "git", "status", "--porcelain").stdout.strip(), "")

    def test_a_dirty_spec_is_refused_before_the_lock_and_under_it(self):
        open(os.path.join(self.repo, SPEC), "a").write("half edit\n")
        rc, out = self.ss()
        self.assertEqual(rc, 1)
        self.assertIn("already dirty", out)
        self.env["STRATEGIST_LOCKED"] = "1"   # an edit that lands between the outer check and the lock
        rc, out = self.ss()
        self.assertEqual(rc, 1)
        self.assertIn("already dirty", out)
        self.assertEqual(self.sh(self.repo, "git", "log", "-1", "--format=%s").stdout.strip(), "seed")


class Wrapper(Fixture):
    """`run reconcile` commits the spec a `spec-status` call changed, by path, with the owned files - and nothing else under roadmap/."""
    def setUp(self):
        super().setUp()
        os.environ["STRATEGIST_NO_DEFER"] = "1"
        os.environ["CLAUDE_BIN"] = os.path.join(HERE, "fake_claude.py")
        os.environ["STRAT_BIN"] = BIN
        os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        os.chmod(os.path.join(HERE, "fake_claude.py"), 0o755)
        self.w(SPEC, NEWEST_FIRST)
        self.w("roadmap/specs/50-other.md", "Status: other\n\n## Log\n- 2026-10-01 - x\n")
        self.commit(ago(1), "seed")

    def go(self, action):
        os.environ["FAKE_ACTION"] = action
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", "reconcile", "--origin", "attended"], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def head_files(self):
        return sorted(subprocess.run(["git", "-C", self.repo, "show", "--name-only", "--format=", "HEAD"], capture_output=True, text=True).stdout.split())

    def test_the_spec_is_committed_with_the_owned_files_and_another_spec_stays_dirty(self):
        self.w("roadmap/specs/50-other.md", "Status: other\n\n## Log\n- 2026-10-01 - x\nsomeone's half edit\n")
        rc, out = self.go("spec")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.head_files(), ["agents/state/status.log", SPEC])
        self.assertIn("roadmap/specs/50-other.md", subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)
        self.assertIn("Status: **2026-10-28 - fixture truth.**", open(os.path.join(self.repo, SPEC)).read())

    def sha(self, rel):
        return hashlib.sha256(open(os.path.join(self.repo, rel), "rb").read()).hexdigest()

    def test_an_unchanged_spec_is_committed_and_its_row_carries_the_hash_it_was_written_with(self):
        rc, out = self.go("spec")
        self.assertEqual(rc, 0, out)
        self.assertIn(SPEC, self.head_files())
        row = open(os.path.join(self.repo, "agents/state/status.log")).read().strip().split("\n")[-1].split("\t")
        self.assertTrue(row[4].endswith(" · sha256:" + self.sha(SPEC)), row[4])
        self.assertNotIn("raced", open(os.path.join(self.repo, "agents/state/status-requests.md")).read() if os.path.exists(os.path.join(self.repo, "agents/state/status-requests.md")) else "")

    def test_a_spec_changed_after_spec_status_wrote_it_is_left_in_the_tree_with_a_raced_line(self):
        rc, out = self.go("spec_race")   # the model's spec-status, then an attended edit lands in the same file before the wrapper commits
        self.assertEqual(rc, 0, out)
        self.assertIn("raced", out)
        self.assertNotIn(SPEC, self.head_files())
        self.assertIn("concurrent attended edit", open(os.path.join(self.repo, SPEC)).read())
        self.assertIn(SPEC, subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)   # still dirty
        line = open(os.path.join(self.repo, "agents/state/status-requests.md")).read()
        self.assertIn("· raced · run", line)
        self.assertIn(SPEC, line)
        self.assertIn("agents/state/status.log", self.head_files())   # everything else the run owns was still committed, with the raced line
        self.assertIn("agents/state/status-requests.md", self.head_files())

    def test_a_status_log_row_without_the_hash_commits_nothing(self):
        rc, out = self.go("forged")   # a row the model wrote itself, while the spec carries somebody else's edit
        self.assertEqual(rc, 0, out)
        self.assertNotIn(SPEC, self.head_files())
        self.assertIn(SPEC, subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)

    def test_a_forged_row_with_a_wrong_hash_is_a_raced_line_not_a_commit(self):
        rc, out = self.go("forged_hash")
        self.assertEqual(rc, 0, out)
        self.assertNotIn(SPEC, self.head_files())
        self.assertIn("· raced · run", open(os.path.join(self.repo, "agents/state/status-requests.md")).read())

    def test_status_log_will_not_write_a_spec_row(self):
        for row in ("spec 30-identity-selfhost", "Spec 30", "spec-30"):
            r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "status-log", row, "status line", "rewritten", "x", "--rule", "routine"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, row)
            self.assertIn("spec-status's alone", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/status.log")))
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "status-log", "Watching: x", "watching", "dropped", "x", "--rule", "routine"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)   # every other row name still works

    def test_a_run_that_changed_no_spec_commits_no_spec(self):
        self.w(SPEC, NEWEST_FIRST + "stray edit by someone\n")   # dirty, no spec-status row accounts for it
        head = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        rc, out = self.go("nothing")
        self.assertEqual(rc, 0, out)
        self.assertIn(SPEC, subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)
        self.assertEqual(subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout, head)   # nothing was committed


if __name__ == "__main__":
    unittest.main()
