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


if __name__ == "__main__":
    unittest.main()
