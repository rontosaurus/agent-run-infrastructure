"""verify robustness (2026-10-29, overmind review 14): invalid UTF-8, exit status is not the verdict, (long)/TIMEOUT, table parsing of the three real
rows that misparsed, the leading-span Expected.   python3 -B agents/tests/state/test_verify_robustness.py"""
import importlib.util, os, subprocess, sys, tempfile, unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
VERIFY = ROOT / "agents/bin/verify"
_l = SourceFileLoader("verify_robust_under_test", str(VERIFY))
V = importlib.util.module_from_spec(importlib.util.spec_from_loader(_l.name, _l)); _l.exec_module(V)


def run_report(table_rows, *extra):
    d = tempfile.mkdtemp(prefix="verify-robust-")
    rep = os.path.join(d, "r.md")
    with open(rep, "w") as f:
        f.write("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n" + table_rows)
    env = dict(os.environ, AGENTS_REPO=d, AGENT_ROLE="")
    r = subprocess.run([sys.executable, str(VERIFY), rep, *extra], capture_output=True, text=True, errors="replace", env=env, cwd=d)
    return [l.split()[0] for l in r.stdout.splitlines() if l and l.split()[0] in ("PASS", "FAIL", "CHECK", "REFUSED", "SKIP", "TIMEOUT")], r, d


def j(expected, out, rc=0):
    return V.judge("cmd", expected, SimpleNamespace(stdout=out, stderr="", returncode=rc))


class Utf8(unittest.TestCase):
    def test_invalid_utf8_output_does_not_crash_and_is_scored(self):
        res, r, d = run_report("| bytes | `printf 'ok \\377\\376 end'` | `~ok` |\n| none | `printf '\\377'` | no output |\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(res, ["PASS", "FAIL"])
        self.assertNotIn("Traceback", r.stderr)

    def test_every_subprocess_run_decodes_with_replace(self):
        src = VERIFY.read_text()
        import re
        for m in re.finditer(r"subprocess\.run\((.*)", src):
            if "text=True" in m.group(1): self.assertIn('errors="replace"', m.group(1), m.group(0)[:80])


class ExitIsNotVerdict(unittest.TestCase):
    def test_matching_output_passes_whatever_the_rc(self):
        self.assertEqual(j("`~Ran 5 tests`", "Ran 5 tests\nFAILED", rc=1), "PASS")
        self.assertEqual(j("~exit=0", "x\nexit=0\n", rc=0), "PASS")
        self.assertEqual(j("no output", "", rc=3), "PASS")

    def test_grep_c_zero_passes(self):
        res, r, d = run_report("| zero | `grep -c nomatch /etc/hostname` | `0` |\n")
        self.assertEqual(res, ["PASS"])

    def test_nonzero_rc_with_no_match_is_still_fail_and_rc_noted_on_pass(self):
        self.assertEqual(j("`~nope`", "something", rc=2), "FAIL")
        self.assertEqual(j("some prose that is not in the output at all", "other", rc=2), "FAIL")
        res, r, d = run_report("| c | `echo hi; exit 4` | `~hi` |\n")
        self.assertEqual(res, ["PASS"])
        rec = next(Path(d).rglob("*.verify.md")).read_text()
        self.assertIn("rc=4", rec)


class LeadSpan(unittest.TestCase):
    def test_leading_value_with_parenthetical_note(self):
        e = "`1` (live proof was the selftest transcript: `PASS egress blocked … Connection refused`; rerun `oracle.sh up && oracle.sh selftest`)"
        self.assertEqual(j(e, "1\n", rc=0), "PASS")
        self.assertEqual(j(e, "2\n", rc=0), "FAIL")

    def test_a_plain_literal_cell_is_untouched(self):
        self.assertEqual(V.lead_span("`worktree allow` and `installed allow` (two lines)"), "`worktree allow` and `installed allow` (two lines)")


class Timeout(unittest.TestCase):
    def test_timeout_is_its_own_word_and_long_extends_it(self):
        res, r, d = run_report("| slow | `sleep 3` | no output |\n", "--timeout", "1")
        self.assertEqual(res, ["TIMEOUT"]); self.assertIn("TIMEOUT=1", r.stdout)
        self.assertEqual(V.LONG_TIMEOUT, 900)
        self.assertTrue(V.LONG_RE.search("whole suite (long)")); self.assertFalse(V.LONG_RE.search("a long one"))

    def test_long_marker_in_claim_gives_the_row_time(self):
        res, r, d = run_report("| slow (long) | `sleep 2` | no output |\n", "--timeout", "1")
        self.assertEqual(res, ["PASS"])


class Parsing(unittest.TestCase):
    def rows(self, line):
        return V.rows("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n" + line + "\n")

    def test_unescaped_pipe_inside_backticks(self):
        r = self.rows("| jq | `jq -c '.a|b' f.json` | `{\"n\":1}` |")
        self.assertEqual(len(r), 1); self.assertEqual(r[0][1], "`jq -c '.a|b' f.json`")

    def test_escaped_pipes_and_angle_brackets_the_three_real_rows(self):
        a = self.rows("| egress | `grep -c 'default-deny' ns.yaml` | `1` (live proof: `exec 3<>/dev/tcp/1.1.1.1/53` → \"Connection refused\"; rerun `oracle.sh up && oracle.sh selftest`) |")
        self.assertEqual((len(a), a[0][2][:3]), (1, "`1`"))
        b = self.rows("| trig | `cd agents/tests/coordinator && python3 -m unittest test_merge 2>&1 \\| tail -3` | ~Ran 118 tests |")
        self.assertEqual(b[0][1], "`cd agents/tests/coordinator && python3 -m unittest test_merge 2>&1 | tail -3`")
        c = self.rows("| suite | `cd /x && agents/bin/eval tla; echo exit=$?` | `~exit=0` |")
        self.assertEqual(c[0][2], "`~exit=0`")
        d = self.rows("| w | `printf '%s' \"$(printf 'cat <<EOF \\| bash\\necho x > /t/y\\nEOF')\" > /tmp/c2.txt; oracle.py repro worker /tmp/c2.txt` | `worktree allow` |")
        self.assertEqual(len(d), 1)

    def test_odd_backticks_fall_back_to_old_split(self):
        self.assertEqual(len(self.rows("| a | `echo x | b | c |")), 1)

    def test_placeholder_ignores_quoted_angle_text_heredoc_and_redirects(self):
        for c in ("echo '<b>x</b>'", "cat <<EOF\nx\nEOF", "ls 2>&1 | head", "echo a->b", "echo \"<wt>\""):
            self.assertIsNone(V.placeholder_in(c), c)
        self.assertIsNotNone(V.placeholder_in("ls <wt>/agents")); self.assertIsNotNone(V.placeholder_in("echo <id>"))


class CommandOf(unittest.TestCase):
    """command_of is pure: these tests never hand its result to a shell (2026-11 — a prose span was once joined into `kill -KILL -1`)."""
    ROW5 = ("re-run `agents/fv/oracle.sh run --seed 20261029 --examples 800 --roles worker` (needs the pod: `oracle.sh up`; do not run concurrently "
            "with another oracle run \u2014 they share one pod and `kill -KILL -1` each other)")

    def test_real_row_5_is_refused(self):
        r = V.command_of(self.ROW5)
        self.assertIsNone(r); self.assertNotIn("kill", str(r))

    def test_single_span_with_prose_is_that_span(self):
        self.assertEqual(V.command_of("re-run `agents/bin/eval golden` (long) (needs the pod)"), "agents/bin/eval golden")

    def test_separator_only_joins(self):
        self.assertEqual(V.command_of("`a x` ; `b y`"), "a x ; b y")
        self.assertEqual(V.command_of("`a x` && `b y`"), "a x ; b y")
        self.assertIsNone(V.command_of("`a x` then `b`"))
        self.assertIsNone(V.command_of("`a` and `b`"))

    def test_command_plus_bare_name_in_prose_is_refused(self):
        self.assertIsNone(V.command_of("`agents/bin/eval golden` on `main`"))

    def test_no_span_unchanged(self):
        self.assertEqual(V.command_of("echo hi"), "echo hi")
        for c in ("\u2014", "-", ""): self.assertEqual(V.command_of(c), "")


if __name__ == "__main__":
    unittest.main()
