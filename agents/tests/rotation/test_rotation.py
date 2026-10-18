"""Tests for 80-rotation-and-plan: usage plan, eval carry, rotate.   python3 -m unittest discover -s agents/tests/rotation -v"""
import datetime as dt, json, os, subprocess, tempfile, unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / "bin"

def run(cmd, **env):
    return subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env})

class Plan(unittest.TestCase):
    def test_pro_equivalent_and_runout(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "ceiling.json").write_text(json.dumps({"plan": "max-20x", "target_plan": "pro", "pro_multiplier": 20}))
            Path(d, "plan-usage.tsv").write_text("ts\tid\tfive_hour_util\tfive_hour_resets\tseven_day_util\tseven_day_resets\n"
                "2026-10-17T06:00:00-05:00\ttick\t0.3\t1792308000\t0.09\t1792749600\n")
            Path(d, "usage.tsv").write_text("day\trole\tlist_usd_on_day\n")
            out = run([str(BIN / "usage"), "plan"], USAGE_STATE=d).stdout
            self.assertIn("Pro-equivalent 7 d: 180.0% (9.0% x 20)", out)
            self.assertIn("would have run out on", out)
            j = json.loads(run([str(BIN / "usage"), "plan", "--json"], USAGE_STATE=d).stdout)
            self.assertEqual(j["latest"]["pro_equivalent_pct"], 180.0)

class Carry(unittest.TestCase):
    def test_missing_and_ok(self):
        with tempfile.TemporaryDirectory() as d:
            c = Path(d, "agents/state/carry"); c.mkdir(parents=True)
            now = dt.datetime.now().astimezone()
            (c / "overlord.md").write_text("x")
            rows = [f"{(now - dt.timedelta(minutes=1)).isoformat(timespec='seconds')}\trotate\tLORD\taaaaaaaa\tagents/state/carry/overlord.md\t✓ LORD - a",
                    f"{now.isoformat(timespec='seconds')}\trotate\tJOB\tbbbbbbbb\tagents/state/carry/job-bbbbbbbb.md\t✓ JOB - b",
                    f"{now.isoformat(timespec='seconds')}\tdone\tJOB\tcccccccc\t-\t✓ JOB - c"]
            (c / "closed.tsv").write_text("ts\tkind\trole\tsession\tcarry_path\ttitle\n" + "\n".join(rows) + "\n")
            out = run([str(BIN / "eval"), "carry", "--root", d]).stdout
            self.assertEqual(out.count("CARRY MISSING"), 1)
            self.assertIn("job-bbbbbbbb", out)

class Rotate(unittest.TestCase):
    def test_record_moves_star_and_check(self):
        with tempfile.TemporaryDirectory() as d:
            r = run([str(BIN / "rotate"), "record", "--role", "JOB", "--old", "old-1", "--new", "new-2", "--carry", "x.md",
                     "--title", "✓ JOB - t", "--star-title", "JOB - t (cont.)"], ROTATE_STATE=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(Path(d, "sessions/star-JOB").read_text().startswith("new-2\t"))
            run([str(BIN / "rotate"), "record", "--role", "JOB", "--old", "old-1", "--carry", "x.md", "--title", "✓ JOB - t"], ROTATE_STATE=d)
            self.assertEqual(len(Path(d, "carry/closed.tsv").read_text().splitlines()), 2)   # idempotent per (old, kind)
            self.assertEqual(run([str(BIN / "rotate"), "check", str(Path(d, "nope.md"))]).returncode, 1)

if __name__ == "__main__":
    unittest.main()
