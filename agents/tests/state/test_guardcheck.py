"""Stale-guard source (agents/lib/guardcheck.py), rehydrate's STALE GUARD line, and agreement with agents/bin/install.
python3 -m unittest discover -s agents/tests/state -v"""
import importlib.machinery, importlib.util, os, re, shutil, sys, tempfile, unittest

AG = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
sys.path.insert(0, os.path.join(AG, "lib"))
import guardcheck  # noqa: E402


def load_rehydrate():
    l = importlib.machinery.SourceFileLoader("rehydrate_under_test", os.path.join(AG, "bin/rehydrate"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(l.name, l))
    l.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="guardcheck-")
        self.repo, self.hooks = os.path.join(self.tmp, "repo"), os.path.join(self.tmp, "hooks")
        os.makedirs(self.hooks)
        for rel in guardcheck.GUARD_FILES:
            os.makedirs(os.path.dirname(os.path.join(self.repo, rel)), exist_ok=True)
            for p in (os.path.join(self.repo, rel), os.path.join(self.hooks, os.path.basename(rel))):
                with open(p, "w") as f:
                    f.write("same " + rel)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Lib(Base):
    def test_match(self):
        self.assertEqual(guardcheck.stale_guard(self.repo, self.hooks), [])

    def test_differ(self):
        with open(os.path.join(self.hooks, "guard-bash.sh"), "w") as f:
            f.write("old")
        self.assertEqual(guardcheck.stale_guard(self.repo, self.hooks), ["guard-bash.sh"])

    def test_missing(self):
        os.remove(os.path.join(self.hooks, "handoff.py"))
        self.assertEqual(guardcheck.stale_guard(self.repo, self.hooks), ["handoff.py"])


class Rehydrate(Base):
    def test_line_when_stale(self):
        os.remove(os.path.join(self.hooks, "role-guard.py"))
        with open(os.path.join(self.hooks, "handoff.py"), "w") as f:
            f.write("old")
        self.assertEqual(load_rehydrate().guard_alarms(self.repo, self.hooks),
                         ["STALE GUARD role-guard.py, handoff.py — agents/bin/install is the owner's hand"])

    def test_quiet_when_current(self):
        self.assertEqual(load_rehydrate().guard_alarms(self.repo, self.hooks), [])

    def test_never_raises(self):
        self.assertEqual(load_rehydrate().guard_alarms(None, self.hooks), [])


class InstallAgreement(unittest.TestCase):
    def test_install_list_equals_lib_list(self):
        line = next(l for l in open(os.path.join(AG, "bin/install")).read().splitlines() if l.startswith("GUARD_FILES="))
        listed = re.match(r'GUARD_FILES="([^"]*)"', line).group(1).split()
        self.assertEqual(tuple(listed), guardcheck.GUARD_FILES)


if __name__ == "__main__":
    unittest.main()
