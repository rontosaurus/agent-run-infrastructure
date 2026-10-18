"""Tests for archive-state, rehydrate and eval state-size.   python3 -m unittest discover -s agents/tests/state -v"""
import json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.normpath(os.path.join(HERE, "../../bin"))
FIX = os.path.join(HERE, "fixture", "overlord.md")      # frozen copy of overlord.md as of 2026-10-17 (63,661 B)
NOW = "2026-10-17"


def sh(*a, **k):
    return subprocess.run([sys.executable, *a], capture_output=True, text=True, **k)


class Archive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="state-test-")
        self.st = os.path.join(self.tmp, "state")
        os.makedirs(os.path.join(self.st, "archive"))
        shutil.copy(FIX, os.path.join(self.st, "overlord.md"))
        with open(os.path.join(self.st, "notes-to-overmind.md"), "w") as f:
            f.write("# Notes\n\npreamble\n\n<!-- overmind review A -->\n- old 1\n- old 2\n<!-- overmind review B -->\n- new 1\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def total(self):
        d = os.path.join(self.st, "archive")
        return sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d))

    def size(self, n): return os.path.getsize(os.path.join(self.st, n))

    def run_a(self, *x): return sh(os.path.join(BIN, "archive-state"), "--state", self.st, "--now", NOW, *x)

    def test_dry_run_writes_nothing(self):
        before = open(os.path.join(self.st, "overlord.md")).read()
        r = self.run_a()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dry run", r.stdout)
        self.assertEqual(open(os.path.join(self.st, "overlord.md")).read(), before)
        self.assertEqual(self.total(), 0)

    def test_lossless_and_idempotent(self):
        b0 = self.size("overlord.md") + self.size("notes-to-overmind.md")
        r = self.run_a("--apply", "--notes")
        self.assertEqual(r.returncode, 0, r.stderr)
        removed = b0 - self.size("overlord.md") - self.size("notes-to-overmind.md")
        self.assertGreater(removed, 10000)
        self.assertEqual(self.total(), removed)                      # bytes removed == bytes appended
        r2 = self.run_a("--apply", "--notes")
        self.assertIn("nothing to move", r2.stdout)
        self.assertEqual(self.total(), removed)

    def test_every_removed_line_is_in_the_archive(self):
        orig = open(FIX).read().split("\n")
        self.run_a("--apply")
        kept = set(open(os.path.join(self.st, "overlord.md")).read().split("\n"))
        arch = "\n".join(open(os.path.join(self.st, "archive", f)).read() for f in os.listdir(os.path.join(self.st, "archive")))
        for l in orig:
            if l.strip() and l not in kept:
                key = l.split(" (prev ")[0] if l.startswith("Last wake:") else l
                self.assertTrue(key in arch or l.split(" (prev ", 1)[-1] in arch, l[:80])

    def test_headers_and_open_rows_survive(self):
        self.run_a("--apply")
        t = open(os.path.join(self.st, "overlord.md")).read()
        for h in ("| id | spec | brief | model | dispatched | status | report |", "| id | closed | outcome | report |",
                  "| # | asked | initiative | what | staged where | answer |"):
            self.assertIn(h, t)
        for must in ("| 48 | 2026-10-13", "| 51 | 2026-10-13", "| 28 | 2026-10-01", "| 80-state-size |", "| 20-power-recovery |"):
            self.assertIn(must, t)
        self.assertIn("Last wake: 2026-10-10 11:45 CDT", t)
        self.assertNotIn("(prev 2026-10-06", t)

    def test_notes_marker(self):
        self.run_a("--apply", "--notes")
        n = open(os.path.join(self.st, "notes-to-overmind.md")).read()
        self.assertIn("preamble", n); self.assertIn("review B", n); self.assertIn("new 1", n)
        self.assertNotIn("old 1", n)
        self.assertIn("old 2", open(os.path.join(self.st, "archive", "notes-handled.md")).read())


class Rehydrate(unittest.TestCase):
    def test_budget_on_fixture(self):
        d = tempfile.mkdtemp(prefix="state-rh-")
        try:
            shutil.copy(FIX, os.path.join(d, "overlord.md"))
            r = sh(os.path.join(BIN, "rehydrate"), "--state", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLessEqual(len(r.stdout.encode()), 6000)
            self.assertIn("Last wake:", r.stdout)
            self.assertIn("OPEN INITIATIVES", r.stdout)
            self.assertIn("OPEN ASKS", r.stdout)
            self.assertIn("OVER CAP", r.stdout)
            self.assertIn("more; read agents/state/overlord.md)", r.stdout.strip().split("\n")[-1])
        finally:
            shutil.rmtree(d, ignore_errors=True)


class SizeCaps(unittest.TestCase):
    def test_pass_fail_and_one_byte_over(self):
        d = tempfile.mkdtemp(prefix="state-caps-")
        try:
            os.makedirs(os.path.join(d, "agents", "eval")); os.makedirs(os.path.join(d, "agents", "state"))
            json.dump({"size_caps": {"agents/state/overlord.md": 100}}, open(os.path.join(d, "agents/eval/config.json"), "w"))
            f = os.path.join(d, "agents/state/overlord.md")
            open(f, "w").write("x" * 100)
            r = sh(os.path.join(BIN, "eval"), "state-size", "--root", d)
            self.assertEqual(r.returncode, 0, r.stdout); self.assertIn("pass", r.stdout)
            open(f, "w").write("x" * 101)
            r = sh(os.path.join(BIN, "eval"), "state-size", "--root", d)
            self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL", r.stdout)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
