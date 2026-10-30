"""80-strategist-charter (the owner 2026-10-29: "the strategist's primary job is to make sure that all of our state is updated to reflect
what we're actually doing"): `spec-truth`, `recorded`, `direction`, their lines in `drift`, and the weekly `## Direction` lint.
python3 -m unittest discover -s agents/tests/strategist -v"""
import json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import Fixture, ago, run  # noqa: E402

SPEC = """# Spec {n} - fixture

Status: {status}

## Log

{log}
"""


class SpecTruth(Fixture):
    def spec(self, n, status, log):
        self.w("roadmap/specs/%s-x.md" % n, SPEC.format(n=n, status=status, log="\n".join(log)))

    def test_log_newer_than_the_status_line_is_lag_and_reaches_drift(self):
        old = ago(40)
        self.spec("00", "in progress since %s" % old.strftime("%Y-%m-%d"), ["- %s — first." % old.strftime("%Y-%m-%d")])
        self.spec("10", "fresh %s" % ago(2).strftime("%Y-%m-%d"), ["- %s — fresh." % ago(2).strftime("%Y-%m-%d")])
        self.commit(old)
        # a later Log bullet lands on 00 without touching its Status line (the 10-29 case: specs 00 and 10)
        self.spec("00", "in progress since %s" % old.strftime("%Y-%m-%d"),
                  ["- %s — newer work, line not updated." % ago(5).strftime("%Y-%m-%d"), "- %s — first." % old.strftime("%Y-%m-%d")])
        self.commit(ago(5))
        rc, out = run(self.repo, "spec-truth")
        self.assertEqual(rc, 0)
        self.assertRegex(out, r"(?m)^00 · LAG · status %s · log %s \(\+1 newer\)" % (old.strftime("%Y-%m-%d"), ago(5).strftime("%Y-%m-%d")))
        self.assertNotRegex(out, r"(?m)^10 · LAG")
        rc, out = run(self.repo, "drift")
        self.assertIn("Specs · 00 · status-lag · status %s" % old.strftime("%Y-%m-%d"), out)
        self.assertNotIn("Specs · 10 ·", out)

    def test_status_day_is_the_git_change_not_the_newest_date_in_the_text(self):
        # the line names a FUTURE deadline and an old date; it was rewritten 3 days ago - the git day wins, so no lag
        self.spec("60", "monthly loop; next renewal 2099-01-01; since 2026-01-01", ["- %s — x." % ago(4).strftime("%Y-%m-%d")])
        self.commit(ago(3))
        rc, out = run(self.repo, "spec-truth", "--all")
        self.assertRegex(out, r"(?m)^60 · audit · status %s · " % ago(3).strftime("%Y-%m-%d"))

    def test_untouched_line_over_30_days_is_old(self):
        d = ago(45)
        self.spec("20", "parked %s" % d.strftime("%Y-%m-%d"), ["- %s — parked." % d.strftime("%Y-%m-%d")])
        self.commit(d)
        rc, out = run(self.repo, "spec-truth")
        self.assertRegex(out, r"(?m)^20 · old · ")
        self.assertIn("Specs · 20 · status-old", run(self.repo, "drift")[1])

    def test_rotation_audits_three_and_all_audits_every_spec(self):
        d = ago(1).strftime("%Y-%m-%d")
        for n in ("00", "10", "20", "30", "40", "50"):
            self.spec(n, "ok %s" % d, ["- %s — x." % d])
        self.commit(ago(1))
        out = run(self.repo, "spec-truth")[1]
        self.assertEqual(out.count(" · audit · "), 3, out)
        self.assertIn("audit 3", out)
        out = run(self.repo, "spec-truth", "--all")[1]
        self.assertEqual(out.count(" · audit · "), 6, out)

    def test_spec_80_is_flagged_for_the_overmind(self):
        self.spec("80", "x %s" % ago(9).strftime("%Y-%m-%d"), ["- %s — y." % ago(3).strftime("%Y-%m-%d")])
        self.commit(ago(9))
        out = run(self.repo, "spec-truth")[1]
        self.assertRegex(out, r"(?m)^80 · LAG · .*overmind's: note-to-overmind, never spec-status")
        rc, _ = run(self.repo, "spec-status", "80", "--status", "x", "--log", "y", "--evidence", "agents/state/overlord.md")
        self.assertEqual(rc, 1)   # enforced in the tool, not only the prompt (design-review change 4)
        self.assertNotIn("Status: x\n", open(os.path.join(self.repo, "roadmap/specs/80-x.md")).read())

    def test_spec_confirm_is_the_memory_of_a_keep_and_a_newer_bullet_brings_it_back(self):
        old = ago(20).strftime("%Y-%m-%d")
        self.spec("10", "pre-work %s" % old, ["- %s — moved." % ago(6).strftime("%Y-%m-%d"), "- %s — x." % old])
        self.commit(ago(20))
        self.assertIn("10 · LAG", run(self.repo, "spec-truth")[1])
        rc, _ = run(self.repo, "spec-confirm", "10", "--evidence", "roadmap/specs/10-x.md", "--note", "line still true")
        self.assertEqual(rc, 0)
        log = open(os.path.join(self.repo, "agents/state/status.log")).read()
        self.assertRegex(log, r"confirm 10-x\tstatus line\tconfirmed\troadmap/specs/10-x.md · line still true\troutine")
        out = run(self.repo, "spec-truth", "--all")[1]
        self.assertRegex(out, r"(?m)^10 · audit · status %s \(ruled %s\)" % (old, ago(0).strftime("%Y-%m-%d")))
        self.assertNotIn("Specs · 10", run(self.repo, "drift")[1])
        self.assertEqual(run(self.repo, "spec-confirm", "10", "--evidence", "no such thing")[0], 1)

    def test_a_bullet_inside_the_two_day_grace_is_not_lag_yet(self):
        old = ago(10).strftime("%Y-%m-%d")
        self.spec("50", "x %s" % old, ["- %s — a session still running." % ago(1).strftime("%Y-%m-%d"), "- %s — x." % old])
        self.commit(ago(10))
        self.assertNotIn("50 · LAG", run(self.repo, "spec-truth")[1])

    def test_an_overflow_log_folds_into_its_spec(self):
        d = ago(10).strftime("%Y-%m-%d")
        self.spec("40", "x %s" % d, ["- %s — y." % d])
        self.w("roadmap/specs/40-log.md", "# 40 log\n\n## Log\n\n- %s — overflow entry.\n" % ago(2).strftime("%Y-%m-%d"))
        self.commit(ago(10))
        out = run(self.repo, "spec-truth")[1]
        self.assertRegex(out, r"(?m)^40 · LAG · .*overflow entry")
        self.assertNotIn("40-log ·", out)


class Recorded(Fixture):
    def test_each_unrecorded_kind_and_the_recorded_ones_stay_quiet(self):
        ts = ago(2).strftime("%Y%m%d-%H%M")
        self.w("agents/state/overlord.md", "# x\n\n## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
               "| `20-known` | 20 | b | s | 10-27 | dispatched | — |\n\n## Recently closed\n\n| id | closed | outcome | report |\n|---|---|---|---|\n"
               "| `20-shipped` | %s | MERGED | r |\n\n## Watching\n" % ago(1).strftime("%Y-%m-%d"))
        self.w("roadmap/specs/20-x.md", "# 20\n\nStatus: x\n\n## Log\n\n- 2026-10-01 — nothing about it.\n")
        self.w("agents/state/reports/20-known-%s.md" % ts, "## Outcome: DONE\n")
        self.w("agents/state/reports/20-lost-%s.md" % ts, "## Outcome: DONE\n")
        self.w("agents/state/reports/20-ancient-20200101-0000.md", "## Outcome: DONE\n")
        self.w("agents/state/reports/20-rerun-r2.md", "## Outcome: DONE\n")   # the re-run shape (design-review change 5)
        self.w("agents/state/reports/80-review13-wC-strategist.md", "x\n")    # not a run report: no id can be read from it
        self.w("agents/state/handoffs/2026-10-29-1-a.md", "---\nid: 20-orphan\nstatus: open\n---\nwords\n")
        self.w("agents/state/handoffs/2026-10-29-2-b.md", "---\nid: -\nstatus: open\n---\nwords\n")
        self.w("agents/state/handoffs/2026-10-29-3-c.md", "---\nid: 20-gone\nstatus: closed\n---\nwords\n")
        self.w("agents/state/runs/20-ghost.json", json.dumps({"id": "20-ghost", "worktree": "/x", "started": ago(1).isoformat()}))
        self.w("agents/state/runs/strategist-daily.json", json.dumps({"id": "strategist-daily", "started": ago(1).isoformat()}))
        self.commit(ago(1))
        rc, out = run(self.repo, "recorded")
        self.assertEqual(rc, 0)
        self.assertIn("report-no-row · 20-lost · agents/state/reports/20-lost-", out)
        self.assertIn("merged-no-log · 20-shipped · Recently closed", out)
        self.assertIn("handoff-no-row · 20-orphan ·", out)
        self.assertIn("dispatch-no-row · 20-ghost ·", out)
        for quiet in ("20-known", "20-ancient", "20-gone", "strategist-daily", "handoff-no-row · - "):
            self.assertNotIn(quiet, out)
        self.assertIn("report-no-row · 20-rerun · agents/state/reports/20-rerun-r2.md", out)
        self.assertNotIn("80-review13", out)
        self.assertIn("unrecorded: 5", out)
        # ruled once (status-log "recorded <id>" <kind> noted …): never raised again
        self.assertEqual(run(self.repo, "status-log", "recorded 20-ghost", "dispatch-no-row", "noted", "asked the coordinator for the row")[0], 0)
        self.assertNotIn("20-ghost", run(self.repo, "recorded")[1])
        self.assertIn("Recorded · 20-lost · report-no-row", run(self.repo, "drift")[1])
        # recorded = named: a Log line naming the merged id clears it
        self.w("roadmap/specs/20-x.md", "# 20\n\nStatus: x\n\n## Log\n\n- 2026-10-28 — 20-shipped merged.\n")
        self.assertNotIn("20-shipped", run(self.repo, "recorded")[1])


GOALS = """# Goals

| # | Goal | Signal | Where |
|---|---|---|---|
| G1 | **Nothing stays broken.** | s | w |
| G6 | **Self-host keeps shrinking.** | s | w |
| G7 | **Records lands monthly.** | s | w |
"""


class Direction(Fixture):
    def setUp(self):
        super().setUp()
        self.w("roadmap/goals.md", GOALS)
        self.w("agents/state/overlord.md", "# x\n\n## Open initiatives\n\n| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
               "| `20-power` | 20 | b | s | 10-27 | dispatched | — |\n| `80-drifter` | 80 | b | s | 10-27 | dispatched | — |\n\n## Watching\n")
        self.w("agents/state/priorities.md", "re-ranked 2026-10-29 20:00 CT\n\n| # | slot | what | why | next (who) | since | source |\n|---|---|---|---|---|---|---|\n"
               "| 1 | at-pc | power | G1 after the outage | x (framework) | 10-25 | 20-power |\n| 2 | evening | records pull | G7 the brief | y (the owner) | 10-28 | spec 60 |\n")
        self.commit(ago(1))

    def test_goal_mapping_idle_goals_and_no_goal_rows(self):
        rc, out = run(self.repo, "direction")
        self.assertEqual(rc, 0)
        self.assertRegex(out, r"(?m)^G1 · Nothing stays broken\. · serving: #1\(20-power\)$")
        self.assertRegex(out, r"(?m)^G7 · .* · serving: #2$")
        self.assertRegex(out, r"(?m)^G6 · .* · serving: none for ≥3w$")
        self.assertRegex(out, r"(?m)^no goal: 80-drifter$")

    def test_weekly_lint_requires_a_direction_section(self):
        d = ago(0).strftime("%Y-%m-%d")
        self.w("agents/state/brief/%s-weekly.md" % d, "# Weekly hour — %s\n\n## Re-rank\n\n- x\n" % d)
        rc, out = run(self.repo, "lint", "--weekly", "agents/state/brief/%s-weekly.md" % d)
        self.assertEqual(rc, 1)
        self.assertIn("no '## Direction' section", out)
        self.w("agents/state/brief/%s-weekly.md" % d, "# Weekly hour — %s\n\n## Direction\n\n- **G1** — #1 power recovery\n- no goal: 80-drifter\n" % d)
        self.assertEqual(run(self.repo, "lint", "--weekly", "agents/state/brief/%s-weekly.md" % d), (0, ""))


if __name__ == "__main__":
    unittest.main()
