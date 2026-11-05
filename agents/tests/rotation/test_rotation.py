"""Tests for 80-rotation-and-plan: usage plan, eval carry, rotate.   python3 -m unittest discover -s agents/tests/rotation -v"""
import datetime as dt, json, os, subprocess, tempfile, time, unittest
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

class StarCAS(unittest.TestCase):   # F2/F3/F4 (80-fv-protocol-fixes): --expect, --clear-if, --token, the generation field, rotate's CAS
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); d = self.d = self.t.name
        for sub in ("agents/bin", "agents/lib", "agents/state/sessions"): Path(d, sub).mkdir(parents=True)
        Path(d, "agents/bin/star").write_text((BIN / "star").read_text()); Path(d, "agents/bin/star").chmod(0o755)
        Path(d, "agents/lib/role.sh").write_text('#!/bin/sh\necho "${STUB_SID:-cli-1}"\n'); Path(d, "agents/lib/role.sh").chmod(0o755)
        self.f = Path(d, "agents/state/sessions/star-ADJ")

    def tearDown(self):
        self.t.cleanup()

    def star(self, *a, sid="cli-1"):
        return subprocess.run([str(Path(self.d, "agents/bin/star")), *a], capture_output=True, text=True,
                              env=dict(os.environ, AGENTS_REPO=self.d, STUB_SID=sid))

    def test_expect_writes_only_what_was_read(self):
        self.assertEqual(self.star("--token", "ADJ").stdout.strip(), "-")
        self.assertEqual(self.star("ADJ", "a", "* ADJ - x", "--expect", "-").returncode, 0)
        self.assertEqual(self.f.read_text(), "a\t* ADJ - x\tcli-1\t1\n")
        self.assertEqual(self.star("--token", "ADJ").stdout.strip(), "a#1")
        r = self.star("ADJ", "b", "* ADJ - y", "--expect", "-")                 # someone wrote since: refused, nothing written
        self.assertEqual((r.returncode, r.stdout.strip()), (3, "mismatch a#1"))
        self.assertEqual(self.star("ADJ", "a", "* ADJ - x2", "--expect", "a#1").returncode, 0)   # the holder refreshes: gen 2
        r = self.star("ADJ", "b", "* ADJ - y", "--expect", "a#1")              # the ABA field 1 alone would miss
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.star("ADJ", "b", "* ADJ - y", "--expect", "a").returncode, 0)      # bare id = field 1 only (rotate's form)
        self.assertTrue(self.f.read_text().startswith("b\t"))
        self.assertEqual(self.star("ADJ", "c", "t", "--force").returncode, 2)

    def test_replacing_the_adj_star_saves_the_old_line_and_a_timestamp_to_prev(self):   # 2026-11-04: the handoff.py `from:` window reads it
        prev = Path(self.d, "agents/state/sessions/star-ADJ.prev")
        self.star("ADJ", "a", "* ADJ - x")
        self.assertFalse(prev.exists())                                   # nothing was replaced
        self.star("ADJ", "a", "* ADJ - x2")
        self.assertFalse(prev.exists())                                   # the holder refreshing its own star is not a takeover
        self.assertEqual(self.star("ADJ", "b", "* ADJ - y", sid="cli-2").returncode, 0)
        lines = prev.read_text().splitlines()
        self.assertEqual(lines[0], "a\t* ADJ - x2\tcli-1\t2")
        self.assertLess(abs(int(lines[1]) - time.time()), 60)
        self.assertTrue(self.f.read_text().startswith("b\t"))
        self.star("COORD", "c1", "* COORD - 1"); self.star("COORD", "c2", "* COORD - 2")
        self.assertFalse(Path(self.d, "agents/state/sessions/star-COORD.prev").exists())   # ADJ only

    def test_clear_if_deletes_only_the_named_star(self):
        self.star("ADJ", "a", "* ADJ - x")
        r = self.star("--clear-if", "ADJ", "old")
        self.assertEqual(r.returncode, 3); self.assertTrue(self.f.exists())
        self.assertEqual(self.star("--clear-if", "ADJ", "a").returncode, 0); self.assertFalse(self.f.exists())
        self.assertEqual(self.star("--clear-if", "ADJ", "a").returncode, 0)    # absent: nothing to do

    def test_rotate_coord_writes_the_row_only(self):   # F1b: rotation.md's `rotate record --role COORD|STRAT` works; the star is the successor's
        st = Path(self.d, "agents/state")
        r = run([str(BIN / "rotate"), "record", "--role", "STRAT", "--old", "s-old", "--new", "s-new", "--carry", "x.md", "--title", "✓ STRAT - d"],
                ROTATE_STATE=str(st))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("\tSTRAT\ts-old\t", Path(st, "carry/closed.tsv").read_text())
        self.assertFalse(Path(st, "sessions/star-STRAT").exists())

    def test_rotate_moves_the_star_only_from_old(self):
        st = Path(self.d, "agents/state")
        self.f.write_text("newer\t* ADJ - n\tcli-9\t4\n")
        r = run([str(BIN / "rotate"), "record", "--role", "ADJ", "--old", "old-1", "--new", "succ", "--carry", "x.md",
                 "--title", "✓ ADJ - t", "--star-title", "* ADJ - t (cont.)"], ROTATE_STATE=str(st))
        self.assertIn("NOT moved", r.stdout); self.assertTrue(self.f.read_text().startswith("newer\t"))
        self.f.write_text("old-1\t* ADJ - t\tcli-1\t4\n")
        run([str(BIN / "rotate"), "record", "--role", "ADJ", "--old", "old-1", "--new", "succ", "--carry", "x.md",
             "--title", "✓ ADJ - t", "--star-title", "* ADJ - t (cont.)"], ROTATE_STATE=str(st))
        self.assertEqual(self.f.read_text(), "succ\t* ADJ - t (cont.)\t\t5\n")

    def test_rotate_leaves_an_empty_adj_star_to_the_successor(self):   # Stars-ADJ-cas (r2): a newer holder closed; no field-3-less write
        st = Path(self.d, "agents/state")
        if self.f.exists(): self.f.unlink()
        r = run([str(BIN / "rotate"), "record", "--role", "ADJ", "--old", "old-1", "--new", "succ", "--carry", "x.md",
                 "--title", "✓ ADJ - t", "--star-title", "* ADJ - t (cont.)"], ROTATE_STATE=str(st))
        self.assertIn("NOT moved", r.stdout); self.assertFalse(self.f.exists())
        r = run([str(BIN / "rotate"), "record", "--role", "JOB", "--old", "j-1", "--new", "j-2", "--carry", "x.md",
                 "--title", "✓ JOB - t"], ROTATE_STATE=str(st))
        self.assertEqual(Path(st, "sessions/star-JOB").read_text(), "j-2\t\t\t1\n")   # a JOB's first rotation still records its successor


if __name__ == "__main__":
    unittest.main()
