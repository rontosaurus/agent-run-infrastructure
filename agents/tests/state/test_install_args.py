"""Tests for agents/bin/install argument gate (2026-10-26: `--help` once ran a full install).   python3 -m unittest discover -s agents/tests/state -v
install hardcodes REPO and ~/.claude, so a temp HOME does not isolate a real run: only --help and unknown args are exercised (both must exit
before any side effect), and the asserts are exit code + output; the temp HOME/overrides are belt and braces."""
import os, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL = os.path.normpath(os.path.join(HERE, "../../bin/install"))


class InstallArgs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="install-args-")
        self.home = os.path.join(self.tmp, "home"); os.makedirs(self.home)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_install(self, *args):
        env = dict(os.environ, HOME=self.home, INSTALL_SETTINGS=os.path.join(self.tmp, "settings.json"),
                   INSTALL_ROLES_DIR=os.path.join(self.tmp, "roles"), INSTALL_HOOKS_DIR=os.path.join(self.tmp, "hooks"),
                   ROLE_GUARD_STATE=os.path.join(self.tmp, "rg"))
        return subprocess.run([INSTALL, *args], capture_output=True, text=True, env=env)

    def test_help_exits_0_with_usage(self):
        for flag in ("--help", "-h"):
            r = self.run_install(flag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("usage: install", r.stdout)
            for f in ("--check", "--wire-role-guard", "--roles-only", "--merge-settings"):
                self.assertIn(f, r.stdout)
            self.assertNotIn("install: ok", r.stdout)
            self.assertEqual(os.listdir(self.home), []); self.assertEqual(os.listdir(self.tmp), ["home"])

    def test_unknown_argument_exits_2(self):
        for args in (("--bogus",), ("--check", "--bogus"), ("--bogus", "--help")):
            r = self.run_install(*args)
            self.assertEqual(r.returncode, 2, r.stdout)
            self.assertIn("install: unknown argument '--bogus'", r.stderr)
            self.assertIn("usage: install", r.stderr)
            self.assertEqual(r.stdout, "")
            self.assertEqual(os.listdir(self.home), []); self.assertEqual(os.listdir(self.tmp), ["home"])


if __name__ == "__main__":
    unittest.main()
