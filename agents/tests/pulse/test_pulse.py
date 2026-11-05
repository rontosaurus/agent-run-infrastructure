"""agents/bin/pulse: grouping, window, marker, sections, previous-pulse diff, empty suggestions, read-only inputs.   python3 -m unittest discover -s agents/tests/pulse -v"""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

PULSE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../bin/pulse"))
DRIFT = [
    "2026-11-03T10:00:00-06:00 | classifier-deny | 40-vpn | worker: ./run-gates 12 — denied by the classifier",
    "2026-11-02T10:00:00-06:00 | classifier-deny | 40-vpn | worker: ./run-gates 99 — denied by the classifier",
    "2026-10-30T10:00:00-06:00 | classifier-deny | - | worker: ./run-gates 7 — denied by the classifier",
    "2026-11-03T11:00:00-06:00 | waived-verify | 50-x | a single waiver",
    "2026-11-03T12:00:00-06:00 | hook-block:H4 | - | coordinator: matched: git push",
    "2026-11-03T12:01:00-06:00 | hook-block:H4 | - | coordinator: matched: git push",
    "2026-11-03T12:02:00-06:00 | hook-ask:H4 | - | interactive: matched: reboot",
    "2026-09-01T10:00:00-06:00 | classifier-deny | - | worker: ./run-gates 1 — denied by the classifier",   # outside the window
]


class Pulse(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pulse-test-"))
        st = self.tmp / "agents/state"
        for d in ("debriefs", "reports"):
            (st / d).mkdir(parents=True)
        (st / "drift.log").write_bytes(("\n".join(DRIFT) + "\n").encode("utf-8") + b"bad \xff\xfe line | x\n")   # invalid UTF-8 present
        (st / "notes-to-overmind.md").write_text(
            "- 2026-10-01 (interactive) — old note before the marker about widgets\n<!-- overmind review 2026-10-28 (x) -->\n"
            "- 2026-11-01 (interactive) — the coordinator could not reply 3 times\n- 2026-11-03 (adjutant) — the coordinator could not reply 9 times\n")
        (st / "debriefs/2026-11-03-coordinator-e444a3a7.md").write_text(
            "# d\n\n1. **Spent.** all of it.\n2. **Friction.** The coordinator could not reply to the adjutant today.\n3. **Guesses.** none\n4. **Rules.** Nothing.\n5. **Successor.** x\n")
        (st / "reports/60-a-20261102-1000.md").write_text("# r\n## Outcome\nok\n## Drift / friction\n- The coordinator could not reply again, 5 times.\n## Needs the owner\n- not this\n")
        (st / "reports/60-b-20261102-1100.md").write_text("# r\n## Drift / friction\nnone\n")
        self.out = st / "pulse.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_pulse(self, *a):
        r = subprocess.run([sys.executable, PULSE, "--repo", str(self.tmp), "--now", "2026-11-04", *a], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout, self.out.read_text()

    def snapshot(self):
        return {str(p): p.read_bytes() for p in (self.tmp / "agents/state").rglob("*") if p.is_file() and p != self.out}

    def test_ranks_groups_and_window(self):
        out, t = self.run_pulse()
        i_deny = t.index("**3× drift:classifier-deny**")      # numbers normalised; the 09-01 line is outside 14 days
        self.assertIn("last 2026-11-03", t[i_deny:])
        self.assertNotIn("single waiver", t.split("## Suggested")[0].split("Keeps coming up")[1])   # count 1 is not 'recurring'
        self.assertIn("note", t)

    def test_notes_only_after_marker_and_cross_source_wording_groups_apart_by_kind(self):
        _, t = self.run_pulse()
        self.assertNotIn("widgets", t)
        self.assertIn("2× note", t)            # the two notes group (3 vs 9 normalised)
        self.assertIn("debrief:friction", t.split("<!-- pulse-keys")[1])
        self.assertIn("report:friction", t.split("<!-- pulse-keys")[1])
        self.assertNotIn("not this", t)          # only the Drift / friction section of a report

    def test_new_since_previous_and_nudge(self):
        out, t = self.run_pulse()
        self.assertIn("first pulse", t)
        self.assertIn("nudge: yes", out)
        out, t = self.run_pulse()                # same inputs again
        self.assertIn("Nothing new.", t)
        self.assertEqual(out.splitlines()[-1], "nudge: no")
        (self.tmp / "agents/state/drift.log").write_text("2026-11-04T01:00:00-06:00 | hook-block | - | brand new thing happened\n", encoding="utf-8")
        out, t = self.run_pulse("--now", "2026-11-04")
        self.assertIn("brand new thing", t.split("Keeps coming up")[0])

    def test_guard_kinds_hidden_by_default_all_shows(self):
        out, t = self.run_pulse()
        self.assertNotIn("drift:hook-block:H4", t.split("<!-- pulse-keys")[0].split("Keeps coming up")[1])
        self.assertIn("Guard activity (hook asks and blocks): 3 in 14 days", t)
        out, t = self.run_pulse("--all")
        self.assertIn("**2\u00d7 drift:hook-block:H4**", t)
        self.assertNotIn("Guard activity", t)

    def test_other_hook_kinds_are_guard_too_and_by_initiative(self):
        with open(self.tmp / "agents/state/drift.log", "a") as f:
            f.write("2026-11-03T13:00:00-06:00 | hook-block:H2 | 40-vpn | bws thing\n2026-11-03T13:01:00-06:00 | hook-block:H2 | 40-vpn | bws thing\n")
        _, t = self.run_pulse()
        self.assertIn("Guard activity (hook asks and blocks): 5 in 14 days", t)
        self.assertIn("## By initiative (drift lines)\n\n- 40-vpn: 2\n- 50-x: 1", t)    # the guard lines are not counted

    def test_suggested_fixes_empty_then_kept(self):
        _, t = self.run_pulse()
        self.assertIn("## Suggested fixes (the overmind's)\n\n- (empty", t)
        self.out.write_text(t.replace("- (empty — the overmind writes here)", "- fix the reply path (overmind, 11-05)"))
        _, t2 = self.run_pulse()
        self.assertIn("fix the reply path", t2)

    def test_inputs_untouched_and_no_model(self):
        before = self.snapshot()
        self.run_pulse(); self.run_pulse()
        self.assertEqual(before, self.snapshot())
        src = Path(PULSE).read_text()
        import re
        imported = set(re.findall(r"^\s*(?:import|from)\s+([\w., ]+)", src, re.M))
        self.assertFalse({"subprocess", "urllib", "socket", "http", "requests"} & {x.strip() for s in imported for x in s.split(",")}, imported)

    def test_missing_inputs_do_not_crash(self):
        shutil.rmtree(self.tmp / "agents/state/debriefs"); (self.tmp / "agents/state/drift.log").unlink()
        out, t = self.run_pulse()
        self.assertIn("Could not read", t)
        self.assertIn("drift.log", t)

    def test_docstring_says_free_text_groups_weakly(self):
        self.assertIn("Free text groups weakly", Path(PULSE).read_text())

    def test_phone_readable(self):
        _, t = self.run_pulse()
        body = t.split("<!-- pulse-keys")[0]
        self.assertNotIn("|", body)
        self.assertLess(max(len(l) for l in body.splitlines()), 140)


class Nudge(Pulse):
    NUDGE = os.path.join(os.path.dirname(PULSE), "pulse-nudge")

    def go(self, *a):
        calls = self.tmp / "calls.txt"
        fake = self.tmp / "fake-notify"
        fake.write_text('#!/bin/sh\nprintf "%s|" "$@" >> ' + str(calls) + '\n')
        fake.chmod(0o755)
        r = subprocess.run([self.NUDGE, "--repo", str(self.tmp), "--now", "2026-11-04", *a], capture_output=True, text=True, env=dict(os.environ, PULSE_NOTIFY=str(fake)))
        self.assertEqual(r.returncode, 0, r.stderr)
        return calls.read_text() if calls.exists() else ""

    def test_notifies_once_only_on_yes(self):
        c = self.go()
        self.assertEqual(c.count("Framework pulse"), 1)
        self.assertNotIn("run-gates", c)                 # counts only, no log text
        self.assertEqual(self.go(), c)                   # same inputs: no new crossing, no second call

    def test_unit_files_and_target(self):
        d = os.path.normpath(os.path.join(os.path.dirname(PULSE), "../../hosts/node1/systemd/user"))
        self.assertIn("ExecStart=%h/framework/agents/bin/pulse-nudge", open(os.path.join(d, "pulse-nudge.service")).read())
        self.assertIn("OnCalendar=Sun", open(os.path.join(d, "pulse-nudge.timer")).read())
        src = open(self.NUDGE).read()
        for bad in ("notify" + ".notify", "second" + "_device", "curl", "kubectl"):
            self.assertNotIn(bad, src)
        self.assertEqual(src.count("$here/notify"), 1)        # the one call, via the hard-coded-target tool


if __name__ == "__main__":
    unittest.main()
