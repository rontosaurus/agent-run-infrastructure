"""verify's grading of a bare-integer Expected (R4 #22).
python3 -B agents/tests/state/test_verify_judge.py

Before: a short Expected matched as a SUBSTRING of the output, so `0` passed on `10`, `1` on 10-19 and 21, while `grep -c` (which exits 1 when it counts zero)
FAILED a true `0` on its exit status. A bare integer is a number: the stripped output must equal it, or it must appear as a whole number inside text."""
import importlib.util, os, subprocess, sys, tempfile, unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
VERIFY = ROOT / "agents/bin/verify"


def load():
    loader = SourceFileLoader("verify_judge_under_test", str(VERIFY))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(mod)
    return mod


V = load()


def judge(expected, out, rc=0, err=""):
    return V.judge("cmd", expected, SimpleNamespace(stdout=out, stderr=err, returncode=rc))


class Integer(unittest.TestCase):
    def test_zero_is_not_in_ten_and_one_is_not_in_ten_to_nineteen_or_twenty_one(self):
        for exp, out in (("0", "10\n"), ("0", "100\n"), ("0", "20\n"), ("1", "10\n"), ("1", "11\n"), ("1", "19\n"), ("1", "21\n"), ("1", "101\n"), ("2", "12\n"), ("5", "50\n")):
            with self.subTest(expected=exp, out=out.strip()):
                self.assertEqual(judge(exp, out), "FAIL")           # a bare number, and not this one

    def test_the_number_itself_passes_with_or_without_backticks_and_whitespace(self):
        for exp in ("0", "`0`", " 0 ", "`10`", "10"):
            n = exp.strip().strip("`")
            with self.subTest(expected=exp):
                self.assertEqual(judge(exp, n + "\n"), "PASS")
        self.assertEqual(judge("3", "  3  \n\n"), "PASS")

    def test_grep_dash_c_exits_one_on_zero_and_a_true_zero_passes(self):
        self.assertEqual(judge("0", "0\n", rc=1), "PASS")
        self.assertEqual(judge("`0`", "0\n", rc=1), "PASS")

    def test_but_a_nonzero_exit_is_still_a_failure_otherwise(self):
        self.assertEqual(judge("0", "", rc=1), "FAIL")                # no count printed at all
        self.assertEqual(judge("0", "0\n", rc=2), "PASS")             # 2026-10-29: the Expected matched; the exit status is not the verdict
        self.assertEqual(judge("1", "1\n", rc=1), "PASS")
        self.assertEqual(judge("2", "2\n", rc=127), "PASS")
        self.assertEqual(judge("2", "3\n", rc=127), "FAIL")
        self.assertEqual(judge("0", "10\n", rc=1), "FAIL")

    def test_inside_text_only_as_a_whole_number(self):
        self.assertEqual(judge("2", "2 pods running\n"), "PASS")
        self.assertEqual(judge("2", "pods: 2\n"), "PASS")
        self.assertEqual(judge("2", "NAME 2/2 Running\n"), "PASS")                      # a slash is not a digit or a dot
        for out in ("12 pods\n", "pods: 22\n", "v1.2.3\n", "3.2\n", "2.5 GiB\n", "1.2\n"):
            with self.subTest(out=out.strip()):
                self.assertEqual(judge("2", out), "CHECK")                              # cannot tell: the overlord reads it

    def test_stderr_counts_as_output_like_before(self):
        self.assertEqual(judge("0", "", rc=1, err="0\n"), "PASS")
        self.assertEqual(judge("1", "", rc=0, err="10\n"), "FAIL")

    def test_what_is_not_a_bare_integer_grades_as_before(self):
        self.assertEqual(judge("2/2", "NAME 2/2 Running\n"), "PASS")
        self.assertEqual(judge("ok", "all ok\n"), "PASS")
        self.assertEqual(judge("1.5", "x 1.5 y\n"), "PASS")
        self.assertEqual(judge("~230/230", "gates 230/230 match\n"), "PASS")
        self.assertEqual(judge("~0", "x0y\n"), "PASS")                                   # contains mode is a deliberate substring match
        self.assertEqual(judge("no output", ""), "PASS")
        self.assertEqual(judge("`hello`", "hello\n"), "PASS")


class EndToEnd(unittest.TestCase):
    """through verify, as an unroled caller, on real commands."""
    def run_rows(self, rows):
        d = Path(tempfile.mkdtemp(prefix="verify-judge-"))
        (d / "f.txt").write_text("alpha\nbeta\nalpha\n")
        (d / "r.md").write_text("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n" + "".join(f"| {c} | `{cmd.replace('|', chr(92) + '|')}` | {exp} |\n" for c, cmd, exp in rows))
        home = d / "home"; (home / ".claude/sessions").mkdir(parents=True)
        env = {**os.environ, "AGENTS_REPO": str(d), "AGENT_ROLE": "", "HOME": str(home), "ROLE_GUARD_STATE": str(d / "state")}
        r = subprocess.run([sys.executable, str(VERIFY), str(d / "r.md")], capture_output=True, text=True, env=env, cwd=d)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {l.split("|")[1].strip(): l.split("|")[2].strip() for l in (d / "agents/state/evals/reports/r.verify.md").read_text().splitlines()
                if l.startswith("| ") and not l.startswith("| Claim")}

    def test_zero_vs_ten_one_vs_twenty_one_and_a_true_grep_zero(self):
        got = self.run_rows([("zero vs ten", "echo 10", "0"), ("one vs twenty-one", "echo 21", "1"), ("one vs twelve", "echo 12", "1"),
                             ("ten is ten", "echo 10", "10"), ("true zero from grep -c", "grep -c zzz f.txt", "0"), ("two alphas", "grep -c alpha f.txt", "2"),
                             ("grep -c finds one", "grep -c beta f.txt", "1"), ("a count of zero printed by wc", "grep zzz f.txt | wc -l", "0")])
        self.assertEqual(got, {"zero vs ten": "FAIL", "one vs twenty-one": "FAIL", "one vs twelve": "FAIL", "ten is ten": "PASS", "true zero from grep -c": "PASS",
                               "two alphas": "PASS", "grep -c finds one": "PASS", "a count of zero printed by wc": "PASS"})


if __name__ == "__main__":
    unittest.main()
