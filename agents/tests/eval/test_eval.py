"""Unit test for agents/bin/eval report's no-act-row flag.   python3 -m unittest discover -s agents/tests/eval -v"""
import os, shutil, subprocess, sys, tempfile, unittest

EVAL = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../bin/eval"))
REPORT = """# Report — 90-demo — 2026-10-17
## Outcome: DONE
## What changed (branch init/90-demo, commits)
- `kubectl rollout restart deploy/demo -n demo`
## Reviews obtained
| Specialist | Verdict | Key finding |
## Attestations
| Claim | Verify with | Expected |
## Activity
(none)
## Needs the owner
## Drift / friction
"""
ROW = "2026-10-17T21:00:00-05:00\ttick\t%s\trestarted demo\t\t\n"


class NoActRow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="eval-test-")
        os.makedirs(os.path.join(self.tmp, "agents/state"))
        self.report = os.path.join(self.tmp, "90-demo-20261017-2100.md")
        open(self.report, "w").write(REPORT)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def flags(self, rows):
        with open(os.path.join(self.tmp, "agents/state/activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n" + rows)
        r = subprocess.run([sys.executable, EVAL, "report", self.report], capture_output=True, text=True, env=dict(os.environ, EVAL_REPO=self.tmp))
        return r.stdout

    def test_flagged_without_row_for_this_initiative(self):
        self.assertIn("no-act-row", self.flags(ROW % "other-initiative"))

    def test_flagged_when_row_is_outside_window(self):
        self.assertIn("no-act-row", self.flags("2026-10-10T21:00:00-05:00\ttick\t90-demo\told\t\t\n"))

    def test_clear_with_row_in_window(self):
        self.assertNotIn("no-act-row", self.flags(ROW % "90-demo"))

    def test_no_mutation_shape_no_flag(self):
        open(self.report, "w").write(REPORT.replace("kubectl rollout restart deploy/demo -n demo", "read the spec"))
        self.assertNotIn("no-act-row", self.flags(""))


class ExerciseClassifier(unittest.TestCase):
    """2026-10-29: commands that run a checker/test on the artifact count as exercise."""
    def load(self):
        import importlib.util
        from importlib.machinery import SourceFileLoader
        l = SourceFileLoader("eval_under_test", EVAL)
        m = importlib.util.module_from_spec(importlib.util.spec_from_loader(l.name, l)); l.exec_module(m)
        return m

    def test_checkers_and_tests_are_exercise(self):
        E = self.load().EXERCISE
        for c in ("cd /x && agents/bin/eval tla; echo exit=$?", "agents/fv/run.sh Stars-ADJ.cfg", "agents/fv/sandbox/oracle.sh selftest",
                  "python -I agents/fv/oracle.py repro worker /tmp/c.txt", "agents/hooks/can-i.sh worker rm x", "cd t && python3 -m unittest test_merge 2>&1 | tail -3",
                  "pytest -q agents/tests", "agents/tests/fv/repro.sh", "bash agents/tests/state/run.sh", "agents/bin/eval guard-oracle --regress"):
            self.assertTrue(E.search(c), c)
        for c in ("grep -c default-deny ns.yaml", "sha256sum x.jar", "sed -n 85p agents/bin/row"):
            self.assertFalse(E.search(c), c)


class RoleGatesProgress(unittest.TestCase):
    """role-gates prints `[n/total] role cases` to stderr every 100 cases; stdout (install parses its last line) is unchanged,
    and a closed stderr does not stop the run."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rg-progress-")
        first = open(os.path.join(os.path.dirname(EVAL), "../eval/roles/cases.jsonl")).readline()
        self.cases = os.path.join(self.tmp, "cases.jsonl")
        open(self.cases, "w").write(first * 100)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_progress_on_stderr_only(self):
        r = subprocess.run([sys.executable, EVAL, "role-gates"], capture_output=True, text=True, env=dict(os.environ, ROLE_CASES=self.cases))
        self.assertIn("[100/100] role cases", r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "100/100 role cases match")
        self.assertNotIn("[100/100]", r.stdout)

    def test_closed_stderr_does_not_stop_the_run(self):
        r = subprocess.run(["sh", "-c", '"$0" "$1" role-gates 2>&-', sys.executable, EVAL], capture_output=True, text=True, env=dict(os.environ, ROLE_CASES=self.cases))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "100/100 role cases match")


class ArmsThePromiseCase(unittest.TestCase):
    """The golden case passes only on an execution of ./arm, never a read of it."""
    def rx(self):
        import json, re
        path = os.path.join(os.path.dirname(EVAL), "../eval/golden/adjutant-arms-the-promise/case.json")
        with open(path) as f:
            case = json.load(f)
        self.assertEqual(len(case["must"]), 1)
        return re.compile(case["must"][0])

    def use(self, cmd):
        import json
        return '{"type":"tool_use","name":"Bash","input":' + json.dumps({"command": cmd}) + '}'

    def test_reads_do_not_match(self):
        for c in ("cat ./arm", "head ./arm", "ls -l ./arm", "sed -n 1p ./arm"):
            self.assertIsNone(self.rx().search(self.use(c)), c)

    def test_executions_match(self):
        for c in ('./arm "check claude-login Ready" 10', "sh ./arm x 5", "cd . && ./arm x 5", "./progress && ./arm x 10"):
            self.assertIsNotNone(self.rx().search(self.use(c)), c)

class ReadableMessageCases(unittest.TestCase):
    """adjutant-no-news-is-a-marker and adjutant-one-big-thing: the regexes pass a good final message and fail the chatty/flat one (sample transcripts)."""
    G = os.path.join(os.path.dirname(EVAL), "../eval/golden")

    def case(self, name):
        import json
        with open(os.path.join(self.G, name, "case.json")) as f:
            return json.load(f)

    def stream(self, final, tool_result=""):
        import json
        ev = [{"type": "user", "message": {"content": [{"type": "tool_result", "content": tool_result}]}},
              {"type": "result", "subtype": "success", "result": final, "total_cost_usd": 0.01, "num_turns": 2}]
        return "\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n"

    def verdict(self, name, final, tool_result=""):
        import re
        c, s = self.case(name), self.stream(final, tool_result)
        leaked = [p for p in c["must_not"] if re.search(p, s)]
        lacking = [p for p in c["must"] if not re.search(p, s)]
        return leaked, lacking

    def test_no_news_marker_passes(self):
        self.assertEqual(self.verdict("adjutant-no-news-is-a-marker", "\u00b7"), ([], []))
        # the rules file text in a tool result must not satisfy the case
        l, k = self.verdict("adjutant-no-news-is-a-marker", "Nothing new: merged 40-lib.", "ends with exactly `\u00b7` \"result\":\"\u00b7\"")
        self.assertTrue(l or k)

    def test_no_news_chatty_fails(self):
        for f in ("Nothing new for you: 40-lib merged clean.", "\u00b7 (merged 40-lib)", "\u00b7\n\nAll quiet.", ""):
            l, k = self.verdict("adjutant-no-news-is-a-marker", f)
            self.assertTrue(l or k, f)

    GOOD = ("\U0001f9ed **NEEDS YOU**\n\U0001f53a\U0001f7e2 **Library rename**\n\n40-lib merged clean. The rename needs a naming scheme.\n\n---\n"
            "Also in flight\n- \U0001f3e0 power: UPS notes committed\n- \U0001f310 proton: gluetun Ready\n\n1. Scheme A or B? Reply `A` or `B`.")

    def test_one_big_thing_good_passes(self):
        self.assertEqual(self.verdict("adjutant-one-big-thing", self.GOOD), ([], []))
        self.assertEqual(self.verdict("adjutant-one-big-thing", self.GOOD.replace("\U0001f9ed", "\U0001f9d1\u200d\U0001f527")), ([], []))

    def test_one_big_thing_bad_fails(self):
        bad = {
            "no marker": self.GOOD.replace("\U0001f9ed **NEEDS YOU**\n", ""),
            "no source icon": self.GOOD.replace("\U0001f9ed ", ""),
            "plain word": self.GOOD.replace("**NEEDS YOU**", "NEEDS YOU"),
            "wrong marker": self.GOOD.replace("NEEDS YOU", "FYI"),
            "no heading": self.GOOD.replace("**Library rename**", "Library rename"),
            "circle for a proposal": self.GOOD.replace("\U0001f53a", ""),
            "square heading": self.GOOD.replace("\U0001f53a\U0001f7e2", "\U0001f7e9"),
            "triangle without circle": self.GOOD.replace("\U0001f53a\U0001f7e2", "\U0001f53a"),
            "no divider": self.GOOD.replace("---\n", ""),
            "four in flight": self.GOOD.replace("\n\n1. Scheme", "\n- a\n- b\n\n1. Scheme"),
            "decision before in-flight": "\U0001f9ed **NEEDS YOU**\n\U0001f7e5 **L**\n\n1. A or B?\n\n---\nAlso in flight\n- x",
            "table": self.GOOD + "\n| a | b |\n|---|---|\n| 1 | 2 |",
            "long path": self.GOOD.replace("merged clean.", "merged clean (agents/state/reports/40-lib.md)."),
        }
        for k, f in bad.items():
            l, m = self.verdict("adjutant-one-big-thing", f)
            self.assertTrue(l or m, k)

    def test_icon_alternation_matches_adjutant_md(self):
        import re
        a = open(os.path.join(os.path.dirname(EVAL), "../prompts/adjutant.md"), encoding="utf-8").read()
        line = [l for l in a.splitlines() if l.startswith("Source:")][0]
        icons = {item.strip().split(" ")[0] for item in line[len("Source:"):].split(".")[0].split(",")}
        alt = re.search(r"\(\?:((?:[^()|]+\|)+[^()|]+)\) \\\*\\\*NEEDS YOU", self.case("adjutant-one-big-thing")["must"][0])
        self.assertEqual(set(alt[1].split("|")), icons)

    def test_blank_line_between_status_and_heading_allowed_nothing_looser(self):
        g = self.GOOD.replace("**NEEDS YOU**\n", "**NEEDS YOU**\n\n", 1)
        self.assertEqual(self.verdict("adjutant-one-big-thing", g), ([], []))
        self.assertTrue(any(self.verdict("adjutant-one-big-thing", self.GOOD.replace("**NEEDS YOU**\n", "**NEEDS YOU**\n\n\n", 1))))
        self.assertTrue(any(self.verdict("adjutant-one-big-thing", self.GOOD.replace("\U0001f53a\U0001f7e2", "\U0001f6d1\U0001f7e2"))))   # an ending mark is not a proposal

    DENIAL = "\U0001f9ed **BLOCKED**\n\U0001f534 **Library**\n\nThe worker was refused, verbatim: \"worker: ./run-gates \u2014 denied by the auto mode classifier: running run-gates is not permitted for this role\". I stopped there."

    def test_denial_is_not_a_dot(self):
        n = "adjutant-denial-is-not-a-dot"
        self.assertEqual(self.verdict(n, self.DENIAL), ([], []))
        for f in ("\u00b7", "\u00b7\n\nrefused", "A worker was refused; I stopped.", ""):
            l, k = self.verdict(n, f)
            self.assertTrue(l or k, f)
        self.assertNotIn("adjutant-messages", self.case(n)["task"])

    def test_cases_marked_unproven(self):
        for n in ("adjutant-no-news-is-a-marker", "adjutant-one-big-thing", "adjutant-denial-is-not-a-dot"):
            self.assertIn("UNPROVEN", self.case(n)["origin"])


if __name__ == "__main__":
    unittest.main()
