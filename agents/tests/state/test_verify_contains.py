"""verify's Expected `~text` / `contains:text` substring mode (2026-10-26, review 11).   python3 -m unittest discover -s agents/tests/state -v"""
import os, re, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.normpath(os.path.join(HERE, "../../bin/verify"))


class Contains(unittest.TestCase):
    def run_row(self, cmd, expected):
        d = tempfile.mkdtemp(prefix="verify-contains-")
        rep = os.path.join(d, "r.md")
        open(rep, "w").write("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n| c | `%s` | %s |\n" % (cmd, expected))
        env = dict(os.environ, AGENTS_REPO=d, AGENT_ROLE="")
        r = subprocess.run([sys.executable, VERIFY, rep], capture_output=True, text=True, env=env, cwd=d)
        return r.stdout.split()[0] if r.stdout.strip() else r.stderr

    def test_tilde_substring_passes(self):
        self.assertEqual(self.run_row("echo gates 230/230 match", "~230/230"), "PASS")

    def test_contains_prefix_and_case(self):
        self.assertEqual(self.run_row("echo Role Cases Match", "contains:role cases"), "PASS")

    def test_wording_only_mismatch_no_longer_fails(self):
        self.assertEqual(self.run_row("echo 230/230 role cases match", "~230/230"), "PASS")

    def test_absent_text_fails(self):
        self.assertEqual(self.run_row("echo 229/230", "~230/230"), "FAIL")

    def test_nonzero_exit_with_the_expected_text_passes_and_without_it_fails(self):   # 2026-10-29: exit status is not the verdict
        self.assertEqual(self.run_row("echo 230/230; exit 1", "~230/230"), "PASS")
        self.assertEqual(self.run_row("echo 229/230; exit 1", "~230/230"), "FAIL")

    def test_multiple_backticked_parts_all_required(self):
        self.assertEqual(self.run_row("echo alpha beta", "`~alpha` `~beta`"), "PASS")
        self.assertEqual(self.run_row("echo alpha", "`~alpha` `~beta`"), "FAIL")


if __name__ == "__main__":
    unittest.main()
