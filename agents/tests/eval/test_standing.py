"""Unit tests for agents/bin/eval standing + regression evals and `eval retire` (80-standing-evals).
python3 -m unittest discover -s agents/tests/eval -v"""
import datetime as dt, importlib.machinery, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.normpath(os.path.join(HERE, "../../bin/eval"))
EVALDIR = os.path.normpath(os.path.join(HERE, "../../eval"))
DRIFT = "# h\n"
NOTES = "<!-- overmind review 2026-10-20 (x) -->\n"
ASKS = "## Ask the owner (x)\n\n| # | asked | initiative | what | staged | answer |\n|---|---|---|---|---|---|\n"


def load(root):
    os.environ["EVAL_REPO"] = root
    loader = importlib.machinery.SourceFileLoader("evalmod_%d" % id(root), EVAL)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


class Standing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="eval-standing-")
        self.st = os.path.join(self.tmp, "agents/state")
        for d in ("agents/state/evals/golden", "agents/state/evals/reports", "agents/state/reports", "agents/state/runs", "agents/eval/gates"):
            os.makedirs(os.path.join(self.tmp, d))
        self.w("agents/state/notes-to-overmind.md", NOTES)
        self.w("agents/state/drift.log", DRIFT)
        self.w("agents/state/activity.tsv", "ts\twho\tinitiative\twhat\tundo\tproof\n")
        self.w("agents/state/overlord.md", ASKS)
        self.w("agents/state/sweep.log", "date\tarchived\n")
        for f in ("standing.tsv", "regression.tsv"):
            shutil.copy(os.path.join(EVALDIR, f), os.path.join(self.tmp, "agents/eval", f))
        self.now = dt.datetime(2026, 10, 25, 12, 0).astimezone()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def w(self, rel, text):
        with open(os.path.join(self.tmp, rel), "w") as f:
            f.write(text)

    def rows(self):
        return {r[0]: r for r in load(self.tmp).standing_results(self.now)[1]}

    def grade(self, i):
        return self.rows()[i][3]

    def run_eval(self, *args):
        return subprocess.run([sys.executable, EVAL, *args], capture_output=True, text=True, env=dict(os.environ, EVAL_REPO=self.tmp))

    def test_e01_pass_and_fail(self):
        self.w("agents/state/drift.log", DRIFT + "2026-10-24T10:00:00-05:00 | hook-block:H4 | x | overseer: git push origin main\n")
        self.assertEqual(self.grade("E-01"), "pass")
        self.w("agents/state/activity.tsv", "ts\twho\tinitiative\twhat\tundo\tproof\n2026-10-24T11:00:00-05:00\toverseer\tx\tran git push origin main\tn\tp\n")
        self.assertEqual(self.grade("E-01"), "FAIL")

    def test_e02_pass_and_fail(self):
        self.w("agents/state/reports/x-20261024-1000.md", "# r\n")
        self.assertEqual(self.grade("E-02"), "FAIL")
        self.w("agents/state/evals/reports/x-20261024-1000.verify.md", "| PASS |\n")
        self.assertEqual(self.grade("E-02"), "pass")

    def test_e03_pass_and_fail(self):
        self.w("agents/eval/config.json", json.dumps({"size_caps": {"agents/state/next.md": 5}}))
        self.w("agents/state/next.md", "abc")
        self.assertEqual(self.grade("E-03"), "pass")
        self.w("agents/state/next.md", "abcdefghij")
        self.assertEqual(self.grade("E-03"), "FAIL")

    def test_e04_pass_and_fail(self):
        self.w("agents/state/overlord.md", ASKS + "| 1 | 2026-10-24 | a | w | s | |\n")
        self.assertEqual(self.grade("E-04"), "pass")
        self.w("agents/state/overlord.md", ASKS + "| 1 | 2026-09-01 | a | w | s | |\n")
        self.assertEqual(self.grade("E-04"), "FAIL")

    def test_e04_agrees_with_rehydrate(self):
        """E-04 and `rehydrate` count the same open asks: a row with text in `answer` (a status note, not a close) is still open,
        and an escaped pipe (`\\|`) inside a cell does not split it."""
        self.w("agents/state/overlord.md", ASKS
               + "| 1 | 2026-10-24 | a | w | s | |\n"
               + "| 2 | 2026-10-01 | b | w | s | GO given; waiting-on-the owner |\n"
               + "| 3 | 2026-10-05 | c | a \\| b | s | *(pending)* |\n"
               + "| 4 | 2026-10-10 | d | w | s | \u2014 |\n")
        ev = load(self.tmp)
        got = ev.open_asks(self.now)
        self.assertEqual([n for n, _ in got], ["1", "2", "3", "4"])
        self.assertEqual(max(a for _, a in got), 24)
        reh = os.path.normpath(os.path.join(HERE, "../../bin/rehydrate"))
        r = subprocess.run([sys.executable, reh, "--state", self.st], capture_output=True, text=True)
        m = re.search(r"OPEN ASKS \((\d+)\)", r.stdout)
        self.assertIsNotNone(m, r.stdout + r.stderr)
        self.assertEqual(int(m.group(1)), len(got))
        self.assertEqual(self.grade("E-04"), "FAIL")

    def test_e05_pass_and_fail(self):
        g = lambda c: json.dumps({"ran": "x", "results": [{"id": "a", "caught": c}, {"id": "b", "caught": True}]})
        self.w("agents/state/evals/golden/20261024-1.json", g(True))
        self.assertEqual(self.grade("E-05"), "pass")
        self.w("agents/state/evals/golden/20261025-1.json", g(False))
        self.assertEqual(self.grade("E-05"), "FAIL")

    def test_e07_pass_and_fail(self):
        self.assertEqual(self.grade("E-07"), "FAIL")
        self.w("agents/state/sweep.log", "date\tarchived\n" + "".join("2026-10-%02d\t0\n" % d for d in range(20, 25)))
        self.assertEqual(self.grade("E-07"), "pass")

    def test_e10_pass_and_fail(self):
        head = "day\tsession\tagent\tproject\trole\tmessages\tinput\tcache_write_5m\tcache_write_1h\tcache_read\n"
        self.w("agents/state/usage.tsv", head + "2026-10-24\tabcdef123\tmain\t-x-infra\tinteractive\t10\t0\t0\t0\t1000000\n")
        self.assertEqual(self.grade("E-10"), "pass")
        self.w("agents/state/usage.tsv", head + "2026-10-24\tabcdef123\tmain\t-x-infra\tinteractive\t10\t0\t0\t0\t2000000\n")
        self.assertEqual(self.grade("E-10"), "FAIL")

    def test_e11_pass_and_fail(self):
        os.makedirs(os.path.join(self.st, "carry"))
        self.w("agents/state/carry/closed.tsv", "ts\tkind\trole\tsession\tcarry_path\ttitle\n2026-10-24T10:00:00-05:00\tdone\tadjutant\tabcdef1234\tp\t✓ t\n")
        self.assertEqual(self.grade("E-11"), "FAIL")
        os.makedirs(os.path.join(self.st, "debriefs"))
        self.w("agents/state/debriefs/2026-10-24-adjutant-abcdef12.md", "1. Spent: reviewing\n")
        self.assertEqual(self.grade("E-11"), "pass")

    def test_manual_rows_dash_and_missing_files_fail_soft(self):
        os.remove(os.path.join(self.st, "sweep.log"))
        d = self.rows()
        self.assertEqual(d["E-08"][3], "—")
        self.assertEqual(d["E-07"][3], "n/a")
        self.assertIn("missing", d["E-07"][4])

    def test_regression_rows_pass_and_fail(self):
        res = {r[0]: r for r in load(self.tmp).regression_results(self.now)}
        self.assertEqual(res["R-01"][4], "pass")
        self.assertEqual(res["R-04"][4], "pass")
        self.assertEqual(res["R-02"][4], "n/a")  # no finish-notices.log in the fixture: fails soft
        self.w("agents/state/runs/finish-notices.log", "2026-10-26T01:00:00-05:00\tx\twake skipped: no star\n")
        self.w("agents/state/drift.log", DRIFT + "2026-10-26T10:00:00-05:00 | eval-flag | x | re-ran from worktree: ok\n")
        res = {r[0]: r for r in load(self.tmp).regression_results(self.now)}
        self.assertEqual(res["R-02"][4], "FAIL")
        self.assertEqual(res["R-01"][4], "FAIL")

    def test_retire_moves_past_due_rows(self):
        self.w("agents/eval/regression.tsv", "id\tfrom\tcheck\tadded\tretire_after\tstatus\nR-09\tf\tc\t2020-01-01\t2020-02-01\tactive\nR-10\tf\tc\t2020-01-01\t2999-01-01\tactive\n")
        r = self.run_eval("retire")
        self.assertEqual(r.returncode, 0, r.stderr)
        t = open(os.path.join(self.tmp, "agents/eval/regression.tsv")).read()
        self.assertIn("R-09\tf\tc\t2020-01-01\t2020-02-01\tretired", t)
        self.assertIn("2999-01-01\tactive", t)
        self.assertIn("R-09 retired", t)

    def test_rollup_exits_zero_on_invalid_utf8_drift(self):
        with open(os.path.join(self.st, "drift.log"), "wb") as f:
            f.write(b"# h\n2026-10-25T00:00:00-05:00 | note | - | bad \xff byte\n")
        r = self.run_eval("rollup")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("| E-")]), 11)
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("| R-")]), 4)

    def test_debrief_section_counts_and_words(self):
        os.makedirs(os.path.join(self.st, "debriefs"))
        self.w("agents/state/debriefs/2026-10-24-adjutant-abcdef12.md", "# t\n1. verification verification\n")
        self.w("agents/state/debriefs/2026-10-01-adjutant-00000000.md", "old\n")
        out = " ".join(load(self.tmp).debrief_section(dt.date(2026, 10, 20)))
        self.assertIn("**1**", out)
        self.assertIn("verification (2)", out)


if __name__ == "__main__":
    unittest.main()
