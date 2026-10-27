"""coordinate's headless system prompt = coordinator.md minus its `## Live session` section (80-coordinator-live)."""
import importlib.machinery, importlib.util, os, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
COORDINATE = ROOT / "agents/bin/coordinate"
FIXTURE = """# Coordinator

intro line

## Live session

LIVE-ONLY-MARKER the persistent coordinator does things here.
### a subsection that stays inside the live section
more live text

## Headless per ask

HEADLESS-MARKER read-only, one View.

## The View shape

shared shape

## Never

shared never
"""


def load():
    loader = importlib.machinery.SourceFileLoader("coordinate_mod", str(COORDINATE))
    spec = importlib.util.spec_from_loader("coordinate_mod", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class Extraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def test_live_section_dropped_rest_kept(self):
        out = self.m.headless_prompt(FIXTURE)
        self.assertNotIn("Live session", out); self.assertNotIn("LIVE-ONLY-MARKER", out); self.assertNotIn("a subsection", out)
        for keep in ("intro line", "## Headless per ask", "HEADLESS-MARKER", "## The View shape", "shared shape", "## Never", "shared never"):
            self.assertIn(keep, out)

    def test_live_section_last_in_file(self):
        out = self.m.headless_prompt("# T\n\n## Headless per ask\nH\n\n## Live session\nL\nmore\n")
        self.assertIn("## Headless per ask", out); self.assertNotIn("more", out); self.assertNotIn("Live session", out)

    def test_no_live_header_uses_whole_file(self):
        text = "# T\n\n## Headless per ask\nH\n\n## Never\nN\n"
        self.assertEqual(self.m.headless_prompt(text), text)

    def test_header_must_be_exact(self):
        text = "# T\n\n## Live sessions elsewhere\nkept\n"   # not the contract header: nothing is dropped
        self.assertEqual(self.m.headless_prompt(text), text)

    def test_real_prompt_file_has_no_live_section_after_extraction(self):
        src = (ROOT / "agents/prompts/coordinator.md").read_text()
        self.assertNotIn("## Live session", self.m.headless_prompt(src))


class DryRun(unittest.TestCase):
    def test_dry_prints_prompt_path_and_file_has_no_live_section(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            ask = repo / "agents/state/asks/2026-10-25-1-probe.md"
            ask.parent.mkdir(parents=True); ask.write_text("question\n")
            r = subprocess.run([str(COORDINATE), "--dry", str(ask), "--repo", str(repo)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.count("Live session"), 0)       # the attestation: grep -c 'Live session' -> 0
            line = next(l for l in r.stdout.splitlines() if l.startswith("system prompt"))
            path = Path(line.split(": ", 1)[1])
            try:
                self.assertTrue(path.is_file())
                self.assertIn(str(path), r.stdout.split("\n", 1)[1])   # the command passes that file, not the raw coordinator.md
                self.assertNotIn("agents/prompts/coordinator.md --", r.stdout)
                self.assertNotIn("## Live session", path.read_text())
            finally:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
