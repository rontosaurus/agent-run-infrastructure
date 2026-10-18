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


if __name__ == "__main__":
    unittest.main()
