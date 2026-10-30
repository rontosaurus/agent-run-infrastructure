"""Tests for agents/lib/triage.py and its callers.   python3 -m unittest discover -s agents/tests/board -v"""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "../../.."))
sys.path.insert(0, os.path.join(ROOT, "agents/lib"))
import triage  # noqa: E402

os.environ.setdefault("BOARD_CLAUDE_HOME", tempfile.mkdtemp(prefix="board-claude-"))   # subprocess renders must not read the real ~/.claude
os.environ.setdefault("BOARD_AGENTS_CACHE", os.path.join(os.environ["BOARD_CLAUDE_HOME"], "idx.json"))

NOW = dt.datetime(2026, 10, 22, 12, 0)


class Categorise(unittest.TestCase):
    def test_spec_number_and_keywords(self):
        c = triage.category
        self.assertEqual(c("20-direct-door", "20", ""), "Home & network")
        self.assertEqual(c("40-romm", "40", ""), "Media")
        self.assertEqual(c("20-proton-egress", "20", ""), "Privacy & identity")  # id keyword beats the spec number
        self.assertEqual(c("40-recipe-board", "recipes SPEC", ""), "Recipes")
        self.assertEqual(c("80-board-triage", "80", ""), "Framework")
        self.assertEqual(c("60-bankfeed", "60", ""), "Records")
        self.assertEqual(c("70-patching", "70", ""), "Framework")

    def test_asks_without_an_id_fall_back_to_text_then_other(self):
        c = triage.category
        self.assertEqual(c("-", "- (incident: mains outage)", "node1 was commanded off by NUT"), "Home & network")
        self.assertEqual(c("-", "-", "Jellyfin: purge the dangling roots"), "Media")
        self.assertEqual(c("-", "-", "something unrelated"), "Other")

    def test_override_wins(self):
        self.assertEqual(triage.category("40-romm", "40", "", {"40-romm": "Framework"}), "Framework")

    def test_map_file_ignores_junk(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "m.tsv")
            open(p, "w").write("# c\n40-x\tMedia\n40-y\tNotACategory\n\n#5\tFramework\n")
            self.assertEqual(triage.load_map(p), {"40-x": "Media", "#5": "Framework"})
        finally:
            shutil.rmtree(d)


class Owner(unittest.TestCase):
    def test_owner_convention(self):
        self.assertTrue(triage.is_owner("**the owner next:** admin bootstrap"))
        self.assertTrue(triage.is_owner("DONE. Owner: the owner — pick a date"))
        self.assertFalse(triage.is_owner("Next: overlord dispatches design-review; the owner's R1 later"))


class When(unittest.TestCase):
    def test_parse_when(self):
        self.assertEqual(triage.parse_when("2026-10-19", NOW), dt.datetime(2026, 10, 19))
        self.assertEqual(triage.parse_when("10-22 10:14 LORD", NOW), dt.datetime(2026, 10, 22, 10, 14))
        self.assertEqual(triage.parse_when("10-06 (3 rounds)", NOW), dt.datetime(2026, 10, 6))
        self.assertEqual(triage.parse_when("12-30", NOW), dt.datetime(2025, 12, 30))  # future month-day = last year
        self.assertIsNone(triage.parse_when("**not dispatched** — the owner", NOW))


class Idle(unittest.TestCase):
    """A throwaway git repo with dated commits, an activity.tsv line and a runs/ file — the hand-checkable sources."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="triage-")
        self.st = os.path.join(self.d, "agents/state")
        os.makedirs(os.path.join(self.st, "runs"))
        os.makedirs(os.path.join(self.st, "reports"))
        self.git("init", "-q")
        self.write("agents/state/overlord.md", "| a-old | 1 | x |\n| b-commit | 1 | x |\n")
        self.commit("seed", "2026-10-02T12:00:00")

    def tearDown(self):
        shutil.rmtree(self.d)

    def git(self, *a, env=None):
        e = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", **(env or {}))
        subprocess.run(["git", "-C", self.d] + list(a), check=True, capture_output=True, env=e)

    def write(self, rel, text):
        p = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)

    def commit(self, msg, when):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg, env={"GIT_AUTHOR_DATE": when + "+00:00", "GIT_COMMITTER_DATE": when + "+00:00"})

    def row(self, id_, status="Next: x", disp="2026-10-01"):
        return {"id": id_, "spec": "40", "status": status, "dispatched": disp}

    def test_sources_and_idle_days(self):
        self.write("agents/state/reports/b-commit-20261015-1000.md", "r")
        self.commit("b-commit: report", "2026-10-15T10:00:00")  # commit naming it + report touch
        with open(os.path.join(self.st, "activity.tsv"), "w") as f:
            f.write("2026-10-20T09:00:00-05:00\tworker\tc-act\tdid a thing\tundo\tproof\n")
        open(os.path.join(self.st, "runs", "d-run.json"), "w").write("{}")
        ts = dt.datetime(2026, 10, 21, 8, 0).timestamp()
        os.utime(os.path.join(self.st, "runs", "d-run.json"), (ts, ts))
        r = triage.compute(self.d, [self.row("a-old"), self.row("b-commit"), self.row("c-act"), self.row("d-run"), self.row("e-none", disp="2026-10-10")], [], NOW, self.st)
        by = {c["key"]: c for c in r["cards"]}
        self.assertEqual((by["a-old"]["idle"], by["a-old"]["idle_src"]), (20, "row edit"))      # seed commit 10-02 (row edit)
        self.assertEqual(by["b-commit"]["idle"], 7)                                            # newest of: report/commit 10-15
        self.assertEqual((by["c-act"]["idle"], by["c-act"]["idle_src"]), (2, "activity.tsv"))
        self.assertEqual((by["d-run"]["idle"], by["d-run"]["idle_src"]), (1, "runs/"))
        self.assertEqual((by["e-none"]["idle"], by["e-none"]["idle_src"]), (12, "opened"))     # only its dispatch date
        self.assertEqual(r["counts"], {"waiting": 0, "underway": 5, "idle": 3})                # a-old, b-commit, e-none are ≥3 d

    def test_uncommitted_row_edit_counts_as_now(self):
        self.write("agents/state/overlord.md", "| a-old | 1 | changed |\n| b-commit | 1 | x |\n")
        r = triage.compute(self.d, [self.row("a-old")], [], NOW, self.st)
        self.assertEqual(r["cards"][0]["idle"], 0)

    def test_asks_are_owners_and_use_their_own_edit(self):
        ask = {"#": "7", "asked": "2026-10-10", "initiative": "- (jellyfin)", "what": "purge roots", "answer": ""}
        r = triage.compute(self.d, [self.row("x", "**the owner next:** tap it")], [ask], NOW, self.st)
        self.assertEqual(r["counts"]["waiting"], 2)
        self.assertEqual(r["counts"]["underway"], 0)
        a = next(c for c in r["cards"] if c["kind"] == "ask")
        self.assertEqual((a["idle"], a["idle_src"], a["category"]), (12, "opened", "Media"))

    def test_no_repo_degrades(self):
        r = triage.compute(None, [self.row("a-old")], [], NOW)
        self.assertEqual(r["cards"][0]["idle"], 21)


class Agreement(unittest.TestCase):
    """The three numbers are the same in board.json, `board --band` and `rehydrate`."""

    def test_counts_agree_on_the_fixture(self):
        tmp = tempfile.mkdtemp()
        try:
            st = os.path.join(tmp, "agents/state")
            os.makedirs(os.path.join(st, "runs"))
            shutil.copy(os.path.join(HERE, "overlord.fixture.md"), os.path.join(st, "overlord.md"))
            out = os.path.join(tmp, "out")
            subprocess.run([sys.executable, os.path.join(ROOT, "agents/bin/board"), "--repo", tmp, "--out", out, "--now", "2026-10-01T09:00:00"], capture_output=True)
            m = json.load(open(os.path.join(out, "board.json")))["triage"]["counts"]
            band = subprocess.run([sys.executable, os.path.join(ROOT, "agents/bin/board"), "--band", "--repo", tmp, "--now", "2026-10-01T09:00:00"],
                                  capture_output=True, text=True).stdout.splitlines()[1]
            self.assertTrue(band.startswith("asks · %d waiting on you · %d in flight · %d idle ≥3d" % (m["waiting"], m["underway"], m["idle"])))
            self.assertGreater(m["waiting"], 0)
            asks_rows = sum(1 for l in open(os.path.join(st, "overlord.md")).read().split("## Ask the owner")[1].split("\n## ")[0].splitlines()
                            if l.startswith("|") and not l.startswith("| #") and not l.startswith("|--"))
            page = open(os.path.join(out, "index.html")).read()
            self.assertGreaterEqual(m["waiting"], asks_rows)  # every ask row is a Waiting card
            self.assertIn("<h2>Triage</h2>", page)
        finally:
            shutil.rmtree(tmp)

    def test_rehydrate_prints_the_same_line(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "agents/bin/rehydrate")], capture_output=True, text=True, cwd=ROOT)
        b = subprocess.run([sys.executable, os.path.join(ROOT, "agents/bin/board"), "--band", "--repo", ROOT], capture_output=True, text=True)
        import re
        n = re.search(r"TRIAGE  (\d+) waiting on the owner · (\d+) in flight · (\d+) idle", r.stdout)
        k = re.search(r"asks · (\d+) waiting on you · (\d+) in flight · (\d+) idle", b.stdout)
        self.assertTrue(n and k, (r.stdout[:300], b.stdout))
        self.assertEqual(n.groups(), k.groups())


if __name__ == "__main__":
    unittest.main()
