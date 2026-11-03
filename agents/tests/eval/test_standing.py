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
        # E-11 reads the role guard's role files and the live-session registry: never the real ones
        self.rg = os.path.join(self.tmp, "rg")
        os.makedirs(os.path.join(self.rg, "roles"))
        os.makedirs(os.path.join(self.st, "sessions"))
        self.old_rg = os.environ.get("ROLE_GUARD_STATE")
        os.environ["ROLE_GUARD_STATE"] = self.rg

    def tearDown(self):
        if self.old_rg is None:
            os.environ.pop("ROLE_GUARD_STATE", None)
        else:
            os.environ["ROLE_GUARD_STATE"] = self.old_rg
        for d in (os.path.join(self.rg, "roles"),):   # a test may have chmod 000'd these
            if os.path.isdir(d):
                os.chmod(d, 0o755)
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

    def test_e04_inbox_asks(self):
        """review 15: asks for the adjutant/overmind that nobody has claimed/settled are counted; one older than 3 d fails E-04."""
        ak = lambda n, t: self.w("agents/state/asks/" + n, t)
        os.makedirs(os.path.join(self.tmp, "agents/state/asks"))
        self.w("agents/state/overlord.md", ASKS + "| 1 | 2026-10-24 | a | w | s | |\n")
        ak("2026-10-24-1-x.md", "# f\nkind: CONCERN for the overmind/adjutant (channel)\n- fact\n")             # 1 d old, unclaimed: counted, still pass
        ak("2026-10-20-2-y.md", "# f\nkind: CONCERN for the overmind\n- fact\nclaimed: overmind 2026-10-21T09:00:00-05:00\n")   # old but claimed
        ak("2026-10-20-3-z.md", "# f\nkind: FACTS - read-only\n\n## View 2026-10-20T09:00\n- fact\n")                      # an ask TO the coordinator
        row = self.rows()["E-04"]
        self.assertEqual(row[3], "pass")
        self.assertIn("inbox 1 unclaimed (oldest 1 d", row[4])
        self.assertIn("1 open ask(s), oldest 1 d (limits 4 / 14)", row[4])
        ak("2026-10-20-4-w.md", "# f\nkind: DECISION for the Adjutant\n- fact\n")                                  # 5 d old, unclaimed -> FAIL
        row = self.rows()["E-04"]
        self.assertEqual(row[3], "FAIL")
        self.assertIn("inbox 2 unclaimed (oldest 5 d", row[4])
        ak("2026-10-20-4-w.md", "# f\nkind: DECISION for the Adjutant\n- fact\nsettled: done 2026-10-25T09:00:00-05:00\n")
        row = self.rows()["E-04"]
        self.assertEqual(row[3], "pass")
        self.assertIn("inbox 1 unclaimed (oldest 1 d", row[4])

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

    # ---- E-11 (rule changed 2026-10-28): role files minus live sessions vs debriefs; closed.tsv is no longer read -------------------------
    SID_C, SID_S, SID_A, SID_M = "00000000-0000-4000-8000-3096fd05a37e", "00000000-0000-4000-8000-d3e24e0b1e14", "00000000-0000-4000-8000-ff31a8f52b3a", "00000000-0000-4000-8000-f4311ca17b3a"

    def role(self, sid, role, day="2026-10-24", name=None):
        p = os.path.join(self.rg, "roles", name or sid)
        with open(p, "w") as f:
            f.write(role + "\n")
        ts = dt.datetime.fromisoformat(day + "T12:00:00").timestamp()
        os.utime(p, (ts, ts))
        return p

    def live(self, sid, pid=None):
        with open(os.path.join(self.st, "sessions", sid + ".json"), "w") as f:
            json.dump({"session_id": sid, "pid": os.getpid() if pid is None else pid}, f)

    def debrief(self, name):
        os.makedirs(os.path.join(self.st, "debriefs"), exist_ok=True)
        self.w("agents/state/debriefs/" + name, "1. Spent: x\n")

    def ev11(self):
        r = self.rows()["E-11"]
        return r[3], r[4]

    def test_e11_ended_coord_strat_needs_a_debrief(self):
        self.role(self.SID_C, "coordinator")
        g, ev = self.ev11()
        self.assertEqual(g, "FAIL")
        self.assertIn("missing coordinator aaaa1111", ev)
        self.debrief("2026-10-24-coordinator-aaaa1111.md")
        g, ev = self.ev11()
        self.assertEqual(g, "pass")
        self.assertIn("1/1 ended COORD/STRAT", ev)

    def test_e11_closed_tsv_is_not_the_source_any_more(self):
        os.makedirs(os.path.join(self.st, "carry"))
        self.w("agents/state/carry/closed.tsv", "ts\tkind\trole\tsession\tcarry_path\ttitle\n2026-10-24T10:00:00-05:00\tdone\tcoordinator\tabcdef1234\tp\tt\n")
        g, ev = self.ev11()
        self.assertEqual(g, "n/a")
        self.assertIn("no ended COORD/STRAT role file", ev)

    def test_e11_live_session_is_not_graded_but_a_dead_registry_pid_is(self):
        self.role(self.SID_S, "strategist")
        self.live(self.SID_S)                      # this very process: alive
        self.assertEqual(self.ev11()[0], "n/a")
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        self.live(self.SID_S, pid=gone.pid)        # a crash left the registry file behind
        g, ev = self.ev11()
        self.assertEqual(g, "FAIL")
        self.assertIn("missing strategist cccc3333", ev)

    def test_e11_role_file_older_than_the_review_marker_is_ignored(self):
        self.role(self.SID_C, "coordinator", day="2026-10-19")     # marker is 2026-10-20
        self.assertEqual(self.ev11()[0], "n/a")
        self.role(self.SID_C, "coordinator", day="2026-10-20")     # the marker day itself counts
        self.assertEqual(self.ev11()[0], "FAIL")

    def test_e11_a_debrief_of_the_wrong_role_or_session_does_not_count(self):
        self.role(self.SID_S, "strategist")
        self.debrief("2026-10-24-coordinator-cccc3333.md")         # right sid, other role
        self.assertEqual(self.ev11()[0], "FAIL")
        self.debrief("2026-10-24-strategist-dddd4444.md")          # right role, other sid
        self.assertEqual(self.ev11()[0], "FAIL")
        self.debrief("2026-10-24-STRAT-cccc3333.md")               # role alias + right sid
        self.assertEqual(self.ev11()[0], "pass")

    def test_e11_adjutant_and_overmind_are_counted_never_graded(self):
        self.role(self.SID_C, "coordinator")
        self.debrief("2026-10-24-coordinator-aaaa1111.md")
        self.role(self.SID_A, "adjutant")                          # no debrief for this one: still a pass
        self.role(self.SID_M, "overmind")
        self.debrief("2026-10-24-adjutant-bbbb2222.md")
        self.debrief("2026-10-23-MIND-ffff6666.md")
        self.debrief("2026-10-01-adjutant-00000000.md")            # before the marker: not counted
        g, ev = self.ev11()
        self.assertEqual(g, "pass")
        self.assertIn("ADJ/MIND (information, not graded): 2 debrief file(s) since 2026-10-20", ev)

    def test_e11_bookkeeping_files_are_not_role_files(self):
        self.role(self.SID_C, "coordinator", name=self.SID_C + ".seen")
        self.role(self.SID_C, "coordinator", name=self.SID_C + ".peer")
        self.assertEqual(self.ev11()[0], "n/a")

    def test_e11_unreadable_sources_are_na_never_a_pass(self):
        self.role(self.SID_C, "coordinator")
        self.debrief("2026-10-24-coordinator-aaaa1111.md")
        self.assertEqual(self.ev11()[0], "pass")
        shutil.rmtree(os.path.join(self.rg, "roles"))              # role-files directory gone
        g, ev = self.ev11()
        self.assertEqual(g, "n/a")
        self.assertTrue(ev.startswith("n/a: "), ev)
        self.assertIn("unreadable", ev)
        os.makedirs(os.path.join(self.rg, "roles"))
        self.role(self.SID_C, "coordinator")
        shutil.rmtree(os.path.join(self.st, "sessions"))           # cannot tell who is live
        g, ev = self.ev11()
        self.assertEqual(g, "n/a")
        self.assertTrue(ev.startswith("n/a: "), ev)
        self.assertIn("sessions", ev)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_e11_permission_denied_is_na_and_an_unreadable_role_file_never_passes(self):
        p = self.role(self.SID_C, "coordinator")
        self.debrief("2026-10-24-coordinator-aaaa1111.md")
        os.chmod(p, 0)                                             # one role file we cannot read
        g, ev = self.ev11()
        self.assertEqual(g, "n/a")
        self.assertIn("1 role file(s) unreadable", ev)
        os.chmod(p, 0o644)
        os.chmod(os.path.join(self.rg, "roles"), 0)                # the directory itself
        g, ev = self.ev11()
        self.assertEqual(g, "n/a")
        self.assertTrue(ev.startswith("n/a: "), ev)

    def test_e11_standing_row_states_the_new_source(self):
        with open(os.path.join(EVALDIR, "standing.tsv"), encoding="utf-8") as f:
            row = [l.split("\t") for l in f.read().splitlines() if l.startswith("E-11\t")][0]
        check, evidence, pass_when = row[1], row[2], row[3]
        self.assertIn("infra-role-guard/roles", evidence)
        self.assertIn("never written", evidence)
        self.assertNotIn("vs carry/closed.tsv", evidence)
        self.assertIn("COORD/STRAT", check)
        self.assertIn("n/a", pass_when)
        self.assertIn("ADJ/MIND", pass_when)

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
        e11 = [l for l in r.stdout.splitlines() if l.startswith("| E-11 ")]
        self.assertEqual(len(e11), 1)
        self.assertIn("COORD/STRAT", e11[0])
        self.assertIn("ADJ/MIND (information, not graded)", e11[0])

    def test_rollup_golden_ignores_run_file_cases_with_no_directory(self):
        """A case deleted from agents/eval/golden/ must stop counting on the scorecard, however many old run files still name it;
        a directory that exists (tracked or gitignored) still counts."""
        gdir = os.path.join(self.tmp, "agents/eval/golden")
        for c in ("kept-case", "ignored-by-git-case"):       # the second stands for a gitignored-but-present dir
            os.makedirs(os.path.join(gdir, c))
            self.w("agents/eval/golden/%s/case.json" % c, json.dumps({"id": c}))
        res = lambda i, c: {"id": i, "persona": "worker", "model": "sonnet", "caught": c, "turns": 3, "cost_usd": 0.1}
        self.w("agents/state/evals/golden/20261001-100000.json", json.dumps({"ran": "2026-10-01T10:00:00-05:00", "results": [res("kept-case", True), res("deleted-case", False), res("ignored-by-git-case", True)]}))
        self.w("agents/state/evals/golden/20261020-100000.json", json.dumps({"ran": "2026-10-20T10:00:00-05:00", "results": [res("deleted-case", True)]}))
        r = self.run_eval("rollup")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("**2/2 caught**", r.stdout)
        self.assertIn("1 case(s) in old run files have no directory", r.stdout)
        self.assertIn("| kept-case | worker/sonnet | caught |", r.stdout)
        self.assertIn("| ignored-by-git-case | worker/sonnet | caught |", r.stdout)
        self.assertNotIn("| deleted-case |", r.stdout)       # neither its MISS in the old file nor its later catch is a row
        # no deleted case at all: no note, count as before
        os.remove(os.path.join(self.st, "evals/golden/20261020-100000.json"))
        self.w("agents/state/evals/golden/20261001-100000.json", json.dumps({"ran": "2026-10-01T10:00:00-05:00", "results": [res("kept-case", False)]}))
        r = self.run_eval("rollup")
        self.assertIn("**0/1 caught**", r.stdout)
        self.assertNotIn("have no directory", r.stdout)

    def test_debrief_section_counts_and_words(self):
        os.makedirs(os.path.join(self.st, "debriefs"))
        self.w("agents/state/debriefs/2026-10-24-adjutant-abcdef12.md", "# t\n1. verification verification\n")
        self.w("agents/state/debriefs/2026-10-01-adjutant-00000000.md", "old\n")
        out = " ".join(load(self.tmp).debrief_section(dt.date(2026, 10, 20)))
        self.assertIn("**1**", out)
        self.assertIn("verification (2)", out)


if __name__ == "__main__":
    unittest.main()
