"""`strategist arc --roadmap` (80-review13, G9: the spine's status table regenerates from the arc, by the strategist): only the Status cell
(and a Last cell) of each spec row between the two marker comments changes; everything else in ROADMAP.md is byte-identical; a second run is
idempotent; a table without markers is left alone with a notice; `run reconcile` does it after the model run and commits ROADMAP.md.
python3 -m unittest discover -s agents/tests/strategist -v"""
import os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import BIN, REPO, Fixture, ago, run  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RM = "roadmap/ROADMAP.md"
BEGIN = "<!-- status table: regenerated from agents/state/arc.md by agents/bin/strategist arc --roadmap; edit the specs, not this table -->"
END = "<!-- /status table -->"

ROADMAP = """# ROADMAP - fixture

Prose before the table, with a | bare pipe and `code`.

```
00 Foundation   <- a code block that mentions a row
```

*The Status cells below are regenerated from the arc (G9) - edit the specs, not the table.*

%s
| Phase | Spec | Status | Depends on | Unblocks |
|---|---|---|---|---|
| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | **nearly done** - old prose with `code` and a [link](x) | spec \\| 99 | everything |
| 10 Network segmentation | [specs/10-network-segmentation.md](specs/10-network-segmentation.md) |    padded old status    | 00 | 20 |
| 99 No arc entry | [specs/99-nothing.md](specs/99-nothing.md) | old prose that stays | - | - |
| 40 Self-host | [specs/40-selfhost-media.md](specs/40-selfhost-media.md) | old forty | 00 | 41 |
| 70 Operations | [specs/70-update-cadence.md](specs/70-update-cadence.md) | old seventy | 00 | - |
%s

Text after the table, with another table that must not be touched:

| Phase | Spec | Status |
|---|---|---|
| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | stays exactly like this |
""" % (BEGIN, END)

ARC = """updated 2026-10-28 06:05 CT

## Specs
| spec | status | owner | initiatives | last moved | alarms |
|---|---|---|---|---|---|
| 00 | in progress / machine half done | framework | — | 2026-10-20 | — |
| 10 | pre-work done 2026-07-14 | — | — | 2026-10-14 | STALE |
| 40-log | — | — | — | 2026-10-20 | — |
| 40 | 2026-10-26 (40-romm) 264 ROMs quarantined… | framework | 40-x | 2026-10-26 | — |
| 70 | — | — | — | 2026-10-25 | — |

## Outside the phases
| spec | status | owner | initiatives | last moved | alarms |
|---|---|---|---|---|---|
| paint-picker | Live | the owner | — | 2026-09-04 | — |

## Chains
(none yet)

## Moved since 2026-10-28
(none yet)

## Alarms
- none
"""


def cells(line):
    return [c for c in re.split(r"(?<!\\)\|", line)]


class Regen(Fixture):
    def setUp(self):
        super().setUp()
        self.w(RM, ROADMAP)
        self.w("agents/state/arc.md", ARC)

    def rm(self):
        return open(os.path.join(self.repo, RM), newline="").read()

    def go(self, *args):
        return run(self.repo, "arc", "--roadmap", *args)

    def test_only_the_status_cells_change_and_every_other_character_is_untouched(self):
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        old, new = ROADMAP.split("\n"), self.rm().split("\n")
        self.assertEqual(len(old), len(new))
        changed = [i for i, (x, y) in enumerate(zip(old, new)) if x != y]
        self.assertEqual([old[i][:12] for i in changed], ["| 00 Foundat", "| 10 Network", "| 40 Self-ho"])   # 99 has no arc entry, 70's arc status is "—"
        for i in changed:
            co, cn = cells(old[i]), cells(new[i])
            self.assertEqual(len(co), len(cn))
            self.assertEqual([k for k, (p, q) in enumerate(zip(co, cn)) if p != q], [3], old[i])   # cell 3 = Status (cells()[0] is the empty text before the first pipe)
        # the exact new rows, built independently: padding kept, prose replaced, the escaped pipe in "Depends on" intact
        self.assertEqual(new[changed[0]], "| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | in progress / machine half done | spec \\| 99 | everything |")
        self.assertEqual(new[changed[1]], "| 10 Network segmentation | [specs/10-network-segmentation.md](specs/10-network-segmentation.md) |    pre-work done 2026-07-14    | 00 | 20 |")
        self.assertEqual(new[changed[2]], "| 40 Self-host | [specs/40-selfhost-media.md](specs/40-selfhost-media.md) | 2026-10-26 (40-romm) 264 ROMs quarantined… | 00 | 41 |")
        self.assertIn("| 99 No arc entry | [specs/99-nothing.md](specs/99-nothing.md) | old prose that stays | - | - |", new)
        self.assertIn("| 70 Operations | [specs/70-update-cadence.md](specs/70-update-cadence.md) | old seventy | 00 | - |", new)   # arc has no Status for it: left as is
        self.assertTrue(self.rm().endswith("stays exactly like this |\n"))   # the second table, the prose, the code block: byte-identical
        self.assertIn("3 row(s) regenerated", out)
        self.assertIn("2 without an arc entry", out)

    def test_a_second_run_is_idempotent(self):
        self.go()
        first = self.rm()
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.rm(), first)
        self.assertIn("already current", out)

    def test_a_table_without_markers_is_left_alone_with_a_notice(self):
        bare = ROADMAP.replace(BEGIN + "\n", "").replace(END + "\n", "")
        self.w(RM, bare)
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.rm(), bare)
        self.assertIn("no status-table markers", out)

    def test_one_marker_two_begin_markers_or_reversed_markers_are_left_alone(self):
        for broken in (ROADMAP.replace(END + "\n", ""), ROADMAP.replace(BEGIN + "\n", BEGIN + "\n" + BEGIN + "\n"), ROADMAP.replace(BEGIN, "@@").replace(END, BEGIN).replace("@@", END)):
            self.w(RM, broken)
            rc, out = self.go()
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.rm(), broken)
            self.assertIn("no status-table markers", out)

    def test_a_last_column_is_regenerated_too(self):
        t = ROADMAP.replace("| Phase | Spec | Status | Depends on | Unblocks |\n|---|---|---|---|---|", "| Phase | Spec | Status | Last moved | Unblocks |\n|---|---|---|---|---|")
        self.w(RM, t)
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertIn("| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | in progress / machine half done | 2026-10-20 | everything |", self.rm())
        self.assertIn("pre-work done 2026-07-14    | 2026-10-14 | 20 |", self.rm())
        self.assertIn("| old seventy | 00 | - |", self.rm())   # no arc status: neither cell is touched, though the arc has a date for 70
        first = self.rm()
        self.go()
        self.assertEqual(self.rm(), first)

    def test_missing_arc_or_roadmap_is_a_notice_not_a_failure(self):
        os.remove(os.path.join(self.repo, "agents/state/arc.md"))
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.rm(), ROADMAP)
        self.assertIn("no agents/state/arc.md", out)
        os.remove(os.path.join(self.repo, RM))
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertIn("nothing to do", out)

    def test_a_marked_block_with_no_status_column_is_left_alone(self):
        t = ROADMAP.replace("| Phase | Spec | Status | Depends on | Unblocks |", "| Phase | Spec | State | Depends on | Unblocks |")
        self.w(RM, t)
        rc, out = self.go()
        self.assertEqual((rc, self.rm()), (0, t))
        self.assertIn("holds no Spec/Status table", out)

    def test_write_then_roadmap_goes_spec_to_arc_to_table(self):
        os.remove(os.path.join(self.repo, "agents/state/arc.md"))
        self.w("roadmap/specs/00-foundation.md", "# Spec 00\n\nStatus: **bold** truth from the spec, `code` too\n\n## Log\n- 2026-10-27 - x\n")
        self.w("roadmap/specs/10-network-segmentation.md", "# Spec 10\n\nStatus: " + "w" * 260 + "\n\n## Log\n- 2026-10-14 - x\n")
        self.commit(ago(1), "specs")
        rc, out = self.go("--write")
        self.assertEqual(rc, 0, out)
        self.assertIn("| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | bold truth from the spec, code too | spec \\| 99 | everything |", self.rm())
        row10 = next(l for l in self.rm().split("\n") if l.startswith("| 10 Network"))
        self.assertIn("w" * 199 + "…", row10)   # the arc cuts a Status to 200 chars; so does the table
        self.assertNotIn("w" * 201, row10)
        self.assertIn("old prose that stays", self.rm())   # spec 99 does not exist
        self.assertTrue(os.path.exists(os.path.join(self.repo, "agents/state/arc.md")))

    def test_plain_arc_and_arc_write_behave_as_before(self):
        rc, out = run(self.repo, "arc")
        self.assertEqual(rc, 0)
        self.assertIn("## Specs", out)
        self.assertEqual(self.rm(), ROADMAP)   # no --roadmap: ROADMAP.md is never touched


class Commit(unittest.TestCase):
    """`arc --roadmap` outside a run: the status lock, ROADMAP.md committed alone (no status.log row), pushed."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strat-roadmap-")
        self.origin, self.repo = os.path.join(self.tmp, "origin.git"), os.path.join(self.tmp, "r")
        self.clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "STRATEGIST_NO_COMMIT"}
        self.sh(self.tmp, "git", "init", "-q", "--bare", self.origin)
        self.sh(self.tmp, "git", "clone", "-q", self.origin, self.repo)
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            self.sh(self.repo, "git", "config", k, v)
        for d in ("agents/bin", "agents/state", "roadmap"):
            os.makedirs(os.path.join(self.repo, d))
        for t in ("commit-push", "status-lock"):
            shutil.copy(os.path.join(REPO, "agents/bin", t), os.path.join(self.repo, "agents/bin", t))
        open(os.path.join(self.repo, RM), "w").write(ROADMAP)
        open(os.path.join(self.repo, "agents/state/arc.md"), "w").write(ARC)
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write("# x\n")
        self.sh(self.repo, "git", "add", "-A")
        self.sh(self.repo, "git", "commit", "-qm", "seed")
        self.sh(self.repo, "git", "push", "-q", "origin", "HEAD")
        self.env = dict(STATUS_LOCK_FILE=os.path.join(self.tmp, "lock"), CP_REMOTES="origin")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sh(self, cwd, *a, **kw):
        return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, env=dict(self.clean, **kw))

    def arc(self):
        r = self.sh(self.repo, sys.executable, BIN, "--repo", self.repo, "--now", "2026-10-28T21:00:00", "arc", "--roadmap", **self.env)
        return r.returncode, r.stdout + r.stderr

    def head(self):
        return self.sh(self.repo, "git", "rev-parse", "HEAD").stdout

    def test_commits_roadmap_alone_and_pushes_then_a_second_run_commits_nothing(self):
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write("# x\nsomeone's half edit\n")   # dirty, not ours
        rc, out = self.arc()
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(self.sh(self.repo, "git", "show", "--name-only", "--format=", "HEAD").stdout.split()), [RM])
        self.assertEqual(self.sh(self.repo, "git", "log", "-1", "--format=%s").stdout.strip(), "roadmap: status table regenerated from arc.md · 00-foundation 10-network-segmentation 40-selfhost-media")
        self.assertIn("agents/state/overlord.md", self.sh(self.repo, "git", "status", "--porcelain").stdout)
        self.assertEqual(self.head(), self.sh(self.origin, "git", "rev-parse", "HEAD").stdout)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/status.log")))   # no status transition, no row
        h = self.head()
        rc, out = self.arc()
        self.assertEqual(rc, 0, out)
        self.assertIn("already current", out)
        self.assertEqual(self.head(), h)

    def test_a_dirty_roadmap_is_refused(self):
        open(os.path.join(self.repo, RM), "a").write("\nsomeone's half edit\n")
        mid = open(os.path.join(self.repo, RM)).read()
        h = self.head()
        rc, out = self.arc()
        self.assertEqual(rc, 1)
        self.assertIn("already dirty", out)
        self.assertEqual((open(os.path.join(self.repo, RM)).read(), self.head()), (mid, h))


class Wrapper(Fixture):
    """`run reconcile`: after the model run, arc.md's generated tables are refreshed and ROADMAP's status table regenerated from them; ROADMAP.md joins the
    commit set for this step only - and only when it is marked and clean."""
    def setUp(self):
        super().setUp()
        os.environ["STRATEGIST_NO_DEFER"] = "1"
        os.environ["CLAUDE_BIN"] = os.path.join(HERE, "fake_claude.py")
        os.environ["STRAT_BIN"] = BIN
        os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        os.chmod(os.path.join(HERE, "fake_claude.py"), 0o755)
        self.w("roadmap/specs/00-foundation.md", "# Spec 00\n\nStatus: truth about foundation\n\n## Log\n- 2026-10-27 - x\n")
        self.w("roadmap/specs/10-network-segmentation.md", "# Spec 10\n\nStatus: truth about network\n\n## Log\n- 2026-10-14 - x\n")
        self.w(RM, ROADMAP)
        self.w("agents/state/other.md", "not the strategist's\n")

    def go(self, mode="reconcile", action="nothing"):
        os.environ["FAKE_ACTION"] = action
        r = subprocess.run([sys.executable, BIN, "--repo", self.repo, "run", mode, "--origin", "attended"], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def head_files(self):
        return sorted(subprocess.run(["git", "-C", self.repo, "show", "--name-only", "--format=", "HEAD"], capture_output=True, text=True).stdout.split())

    def head(self):
        return subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout

    def rm(self):
        return open(os.path.join(self.repo, RM)).read()

    def test_reconcile_refreshes_arc_regenerates_the_table_and_commits_both(self):
        self.commit(ago(1), "seed")
        self.w("agents/state/other.md", "someone's half edit\n")   # not owned: stays dirty
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.head_files(), ["agents/state/arc.md", RM])
        self.assertIn("| 00 Foundation | [specs/00-foundation.md](specs/00-foundation.md) | truth about foundation | spec \\| 99 | everything |", self.rm())
        self.assertIn("| old seventy |", self.rm())   # no spec file, no arc row: left as is
        self.assertIn("agents/state/other.md", subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)
        self.assertIn("2 row(s) regenerated", out)

    def test_a_second_reconcile_with_nothing_new_commits_nothing(self):
        self.commit(ago(1), "seed")
        self.assertEqual(self.go()[0], 0)
        h = self.head()
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.head(), h)
        self.assertIn("already current", out)

    def test_an_unmarked_roadmap_is_not_touched_and_a_notice_is_printed(self):
        bare = ROADMAP.replace(BEGIN + "\n", "").replace(END + "\n", "")
        self.w(RM, bare)
        self.commit(ago(1), "seed")
        h = self.head()
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.rm(), bare)
        self.assertIn("no status-table markers", out)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/arc.md")))   # the arc step belongs to the marked table: no markers, no churn
        self.assertEqual(self.head(), h)

    def test_a_dirty_roadmap_is_left_alone(self):
        self.commit(ago(1), "seed")
        self.w(RM, ROADMAP + "\nsomeone's half edit\n")
        h = self.head()
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.rm(), ROADMAP + "\nsomeone's half edit\n")
        self.assertIn("uncommitted changes", out)
        self.assertEqual(self.head(), h)

    def test_only_reconcile_runs_the_step(self):
        self.commit(ago(1), "seed")
        for mode in ("attended", "apply"):
            rc, out = self.go(mode=mode)
            self.assertEqual(rc, 0, out)
            self.assertEqual(self.rm(), ROADMAP, mode)

    def test_a_raced_run_does_not_touch_the_roadmap(self):
        self.w("agents/state/overlord.md", "# Overlord state\n\n## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
               "| `a-done` | 40 | b | sonnet | 2026-10-01 | **MERGED** r1 | - |\n\n## Recently closed\n\n- old · 10-01 · MERGED\n\n## Watching\n- plain\n")
        self.commit(ago(1), "seed")
        rc, out = self.go(action="foreign")
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.rm(), ROADMAP)


if __name__ == "__main__":
    unittest.main()
