"""Tests for agents/bin/strategist.   python3 -m unittest discover -s agents/tests/strategist -v"""
import datetime as dt, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "../../.."))
BIN = os.path.join(REPO, "agents/bin/strategist")
SEEDS = os.path.join(REPO, "agents/state")


def run(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["STRATEGIST_NO_COMMIT"] = "1"   # these tests are about the edit; test_commits.py covers the commit
    r = subprocess.run([sys.executable, BIN, "--repo", repo] + list(args), capture_output=True, text=True, env=env)
    return r.returncode, r.stdout


def git(repo, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when.isoformat()
    subprocess.run(["git", "-C", repo] + list(args), check=True, capture_output=True, env=env)


def ago(days):
    return dt.datetime.now().astimezone() - dt.timedelta(days=days)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strat-test-")
        self.repo = os.path.join(self.tmp, "r")
        os.makedirs(os.path.join(self.repo, "agents/state/brief"))
        os.makedirs(os.path.join(self.repo, "roadmap/specs"))
        git(self.repo, "init", "-q")
        open(os.path.join(self.repo, "agents/state/overlord.md"), "w").write("# x\n\n## Open initiatives\n\n## Watching\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def w(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)

    def commit(self, when, msg="c"):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", msg, when=when)


class Lint(unittest.TestCase):
    def lint_with(self, mutate=None):
        tmp = tempfile.mkdtemp(prefix="strat-lint-")
        try:
            st = os.path.join(tmp, "agents/state")
            os.makedirs(st)
            for f in ("arc.md", "priorities.md", "next.md", "threads.md"):
                shutil.copy(os.path.join(SEEDS, f), st)
            if mutate:
                mutate(st)
            return run(tmp, "lint")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_seeded_files_pass(self):
        rc, out = self.lint_with()
        self.assertEqual((rc, out), (0, ""))

    def test_eleven_rows_fails(self):
        def m(st):
            p = os.path.join(st, "priorities.md")
            t = open(p).read().rstrip("\n").split("\n")
            last = max(i for i, l in enumerate(t) if l.startswith("|"))   # the live file ends in prose lines after the table, so t[-1] is not a row
            row = t[last]
            have = sum(1 for l in t if l.startswith("|")) - 2  # body rows in the seed (header + separator excluded)
            open(p, "w").write("\n".join(t[:last + 1] + [row] * (11 - have) + t[last + 1:]) + "\n")  # exactly 11 body rows
        rc, out = self.lint_with(m)
        self.assertEqual(rc, 1)
        self.assertIn("priorities.md: 11 rows, max 10", out)

    def test_row_missing_slot_fails(self):
        def m(st):
            p = os.path.join(st, "priorities.md")   # blank the slot cell of the first body row (the live seed no longer holds a `reply` row)
            ls = open(p).read().split("\n")
            i = next(n for n, l in enumerate(ls) if l.startswith("|") and l.count("|") > 6 and not l.startswith("| #") and "---" not in l)
            cells = ls[i].split("|")
            cells[2] = " "
            ls[i] = "|".join(cells)
            open(p, "w").write("\n".join(ls))
        rc, out = self.lint_with(m)
        self.assertEqual(rc, 1)
        self.assertIn("slot ''", out)

    def test_row_without_who_or_goal_fails(self):
        def m(st):
            p = os.path.join(st, "priorities.md")
            import re
            ls = open(p).read().split("\n")
            i = next(n for n, l in enumerate(ls) if l.startswith("|") and l.count("|") > 6 and not l.startswith("| #") and "---" not in l)
            ls[i] = re.sub(r"G[1-9]", "gx", ls[i]).replace("(framework)", "").replace("(the owner)", "").rstrip()  # the seed is live state: strip the goal and the who from row 1
            open(p, "w").write("\n".join(ls))
        rc, out = self.lint_with(m)
        self.assertEqual(rc, 1)
        self.assertIn("names no goal", out)
        self.assertIn("next must end with", out)

    def test_nobody_is_a_valid_who(self):
        def m(st):
            p = os.path.join(st, "priorities.md")
            ls = open(p).read().split("\n")
            i = next(n for n, l in enumerate(ls) if l.startswith("|") and l.count("|") > 6 and not l.startswith("| #") and "---" not in l)
            ls[i] = ls[i].replace("(framework)", "(nobody)").replace("(the owner)", "(nobody)").replace("(waiting-on-the owner)", "(nobody)")
            open(p, "w").write("\n".join(ls))
        rc, out = self.lint_with(m)
        self.assertNotIn("next must end with", out)

    def test_next_too_long_fails(self):
        def m(st):
            open(os.path.join(st, "next.md"), "w").write("updated 2026-10-18 18:00 CT\n- now · " + " ".join(["w"] * 11) + "\n- on deck · b\n- week · unset\n")
        rc, out = self.lint_with(m)
        self.assertEqual(rc, 1)
        self.assertIn("11 words", out)


class Alarms(Fixture):
    def test_weekly_due_only_after_the_first_sunday(self):
        rc, out = run(self.repo, "alarms", "--now", "2026-10-26T09:00:00")
        self.assertEqual(rc, 0)
        self.assertIn("WEEKLY CHECK-IN DUE 2026-10-25", out)
        _, out = run(self.repo, "alarms", "--now", "2026-10-24T09:00:00")
        self.assertNotIn("WEEKLY", out)
        _, out = run(self.repo, "alarms", "--now", "2026-10-25T18:59:00")  # the Sunday itself, before 19:00
        self.assertNotIn("WEEKLY", out)
        _, out = run(self.repo, "alarms", "--now", "2026-10-25T19:01:00")
        self.assertIn("WEEKLY CHECK-IN DUE 2026-10-25", out)

    def test_weekly_cleared_by_a_filled_decided(self):
        self.w("agents/state/brief/2026-10-25-weekly.md", "# Weekly\n## Decided\n\nyes, all picks (the owner 2026-10-26)\n")
        _, out = run(self.repo, "alarms", "--now", "2026-10-26T09:00:00")
        self.assertNotIn("WEEKLY", out)
        self.w("agents/state/brief/2026-10-25-weekly.md", "# Weekly\n## Decided\n\n")
        _, out = run(self.repo, "alarms", "--now", "2026-10-26T09:00:00")
        self.assertIn("WEEKLY CHECK-IN DUE 2026-10-25", out)

    def test_weekly_json_moves_the_first_date(self):
        self.w("agents/state/weekly.json", '{"first": "2026-11-01"}')
        _, out = run(self.repo, "alarms", "--now", "2026-10-26T09:00:00")
        self.assertNotIn("WEEKLY", out)
        _, out = run(self.repo, "alarms", "--now", "2026-11-02T09:00:00")
        self.assertIn("WEEKLY CHECK-IN DUE 2026-11-01", out)

    def test_priorities_stale_six_days(self):
        stamp = ago(6).strftime("%Y-%m-%d %H:%M")
        self.w("agents/state/priorities.md", "re-ranked %s CT\n" % stamp)
        self.w("agents/state/next.md", "updated %s CT\n" % ago(1).strftime("%Y-%m-%d %H:%M"))
        self.commit(ago(6))
        _, out = run(self.repo, "alarms")
        self.assertIn("PRIORITIES STALE 6d", out)
        self.assertNotIn("NEXT STALE", out)
        self.w("agents/state/next.md", "updated %s CT\n" % ago(4).strftime("%Y-%m-%d %H:%M"))
        self.commit(ago(4), "n")
        _, out = run(self.repo, "alarms")
        self.assertIn("NEXT STALE 4d", out)


class Arc(Fixture):
    def test_every_spec_plus_outside_rows_and_dead_stale_orphan(self):
        today = dt.date.today()
        old = (today - dt.timedelta(days=60)).isoformat()
        self.w("roadmap/specs/91-dead.md", "# s\nStatus: **quiet**\n\n## Log\n- %s did a thing\n" % old)
        self.w("roadmap/specs/92-stale.md", "# s\nStatus: old words\n\n## Log\n- %s recent\n" % today.isoformat())
        self.w("roadmap/specs/93-fresh.md", "# s\nOwner: the owner\nStatus: new\n\n## Log\n- %s recent\n" % today.isoformat())
        self.w("docs/vtt-foundry.md", "**Status: LIVE** ok\n")
        self.w("k8s/paint-picker/README.md", "**Live:** http://x\n")
        self.w("agents/state/overlord.md", "## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
               "| 92-thing | 92 | b | s | 10-01 | MERGED shiny | — |\n\n## Watching\n")
        self.commit(ago(20), "old")
        self.w("roadmap/specs/93-fresh.md", "# s\nOwner: the owner\nStatus: newer\n\n## Log\n- %s recent\n" % today.isoformat())
        self.commit(ago(1), "touch 93")
        rc, out = run(self.repo, "arc")
        self.assertEqual(rc, 0)
        for s in ("| 91 |", "| 92 |", "| 93 |", "| foundry-vtt |", "| paint-picker |"):
            self.assertIn(s, out)
        row = lambda k: next(l for l in out.split("\n") if l.startswith("| %s |" % k))
        self.assertIn("DEAD", row("91"))
        self.assertIn("STALE", row("92")); self.assertNotIn("DEAD", row("92"))
        self.assertNotIn("STALE", row("93")); self.assertIn("the owner", row("93"))
        self.assertIn("ORPHAN", row("92")); self.assertIn("92-thing", row("92")); self.assertIn("framework", row("92"))

    def test_write_keeps_hand_sections(self):
        self.w("roadmap/specs/91-x.md", "Status: s\n\n## Log\n- %s a\n" % dt.date.today().isoformat())
        self.w("agents/state/arc.md", "updated x\n\n## Specs\nold\n\n## Chains\n- A → B · why\n\n## Moved since 2026-10-01\n- moved one\n\n## Alarms\nold\n")
        rc, _ = run(self.repo, "arc", "--write")
        t = open(os.path.join(self.repo, "agents/state/arc.md")).read()
        self.assertEqual(rc, 0)
        self.assertIn("- A → B · why", t); self.assertIn("- moved one", t); self.assertIn("| 91 |", t)
        self.assertTrue(t.startswith("updated 20"))
        self.assertNotIn("\nold\n", t)

    def test_arc_on_the_real_repo_has_a_row_per_spec(self):
        rc, out = run(REPO, "arc")
        n = len([f for f in os.listdir(os.path.join(REPO, "roadmap/specs")) if f.endswith(".md")])
        specs = out.split("## Outside the phases")[0]
        self.assertEqual(len([l for l in specs.split("\n") if l.startswith("| ") and not l.startswith(("| spec", "|---"))]), n)
        self.assertIn("| foundry-vtt |", out); self.assertIn("| paint-picker |", out)


if __name__ == "__main__":
    unittest.main()
