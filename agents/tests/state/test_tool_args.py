"""Flag hygiene of the writing tools in agents/bin (2026-10-26, review 11): -h/--help prints usage and writes nothing; an unknown leading-dash
argument is refused (exit 2) before any side effect; `push` is a thin deprecated shim over `notify`.   python3 -m unittest discover -s agents/tests/state
Only paths that exit BEFORE the side effect are exercised (these tools hardcode the real state files)."""
import os, subprocess, unittest

BIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../bin"))
NOTES = "/home/agent/framework/agents/state/notes-to-overmind.md"


def run(tool, *a):
    return subprocess.run([os.path.join(BIN, tool), *a], capture_output=True, text=True, timeout=20)


class ToolArgs(unittest.TestCase):
    def test_help_prints_usage_exit_0(self):
        for tool in ("note-to-overmind", "act", "drift", "tick", "strategist-heartbeat", "install", "row"):
            r = run(tool, "--help")
            if tool == "row":
                self.assertEqual(r.returncode, 2); continue   # row has always refused (exit 2 + usage)
            self.assertEqual(r.returncode, 0, tool + r.stderr)
            self.assertIn("usage", (r.stdout + r.stderr).lower(), tool)

    def test_unknown_dash_flag_refused_without_side_effect(self):
        before = os.path.getmtime(NOTES) if os.path.exists(NOTES) else None
        for tool in ("note-to-overmind", "act", "drift", "tick", "strategist-heartbeat", "install"):
            r = run(tool, "--bogus-flag")
            self.assertEqual(r.returncode, 2, tool + r.stdout + r.stderr)
        after = os.path.getmtime(NOTES) if os.path.exists(NOTES) else None
        self.assertEqual(before, after)

    def test_push_is_a_shim_for_notify(self):
        r = run("push", "--dry-run", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("deprecated", r.stderr)
        self.assertEqual(r.stdout, run("notify", "--dry-run", "t", "m").stdout)
        self.assertIn("exec", open(os.path.join(BIN, "push")).read())


if __name__ == "__main__":
    unittest.main()
