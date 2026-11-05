"""Tests for `strategist drift`, `close`, `status-log` and `run --dry` (80-status-owner).
   python3 -m unittest discover -s agents/tests/strategist -v"""
import os, subprocess, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import BIN, REPO, Fixture, ago, run  # noqa: E402

HDR = "| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
ASKS = "| # | asked | initiative | what | staged where | answer |\n|---|---|---|---|---|---|\n"


def overlord(e_status="working on it"):
    return ("# Overlord state\n\n## Open initiatives\n\n" + HDR +
            "| `a-done` | 40 | b | sonnet | 2026-10-01 | **MERGED** r1 | `reports/a-done-*.md` |\n"
            "| `b-nodone` | 40 | b | sonnet | 2026-10-01 | LIVE since friday | - |\n"
            "| `c-stale` | 40 | b | sonnet | 2026-10-01 | waiting on the thing | `reports/c-stale-*.md` |\n"
            "| `d-idle` | 40 | b | sonnet | 2026-10-01 | **the owner next:** pick a date | - |\n"
            "| `e-fresh` | 40 | b | sonnet | 2026-10-01 | %s | - |\n\n" % e_status +
            "## Recently closed\n\n- old · 10-01 · MERGED\n\n"
            "## Ask the owner (A2)\n\n" + ASKS +
            "| 7 | 2026-10-01 | x | q | f | the owner 10-20: \"done, applied\" |\n"
            "| 8 | 2026-10-01 | x | q | f | — |\n"
            "| 9 | 2026-10-01 | x | q | f | *(pending the owner)* |\n\n"
            "## Watching\n"
            "- thing one is DONE now\n"
            "- wait by 2020-01-01 for the cert\n"
            "- future check by 2099-01-01\n"
            "- plain line\n\n## Notes to self\n")


class Unowned(Fixture):
    """80-strategist-active: an ask nobody claimed or settled for 24 h is a fact, not an impression (the 2026-10-29-2 ask sat six days)."""
    def asks(self):
        self.w("agents/state/overlord.md", overlord())
        self.w("agents/state/asks/2026-10-29-2-datastore.md", "# Ask: x\ntopic: k3s\nkind: DECISION\n")                    # no owner line, old
        self.w("agents/state/asks/2026-10-29-3-claimed.md", "# Ask\nkind: for the adjutant\nclaimed: adjutant 2026-10-29T23:00\n")
        self.w("agents/state/asks/2026-10-29-4-settled.md", "# Ask\nsettled: done 2026-10-30T01:00\n")
        self.w("agents/state/asks/2026-10-29-5-view.md", "# Ask\n## View 2026-10-29\nfacts\n")                               # the coordinator answered
        self.w("agents/state/asks/2026-11-04-1-fresh.md", "# Ask\nkind: DECISION\n")                                           # < 24 h old
        self.w("agents/state/asks/notes.md", "# no date in the name\n")
        self.commit(ago(1), "asks")

    def lines(self, now):
        rc, out = run(self.repo, "--now", now, "drift")
        self.assertEqual(rc, 0)
        return [l for l in out.split("\n") if l.startswith("Unowned")]

    def test_only_the_ask_with_no_owner_line_and_no_view(self):
        self.asks()
        got = self.lines("2026-11-04T21:00:00")
        self.assertEqual(len(got), 1, got)
        self.assertIn("Unowned · 2026-10-29-2-datastore · no-owner · asks/2026-10-29-2-datastore.md", got[0])
        self.assertIn("[judge]", got[0])
        self.assertIn("after 165 h", got[0])

    def test_the_24_hour_edge(self):
        self.asks()
        # the 11-04 ask turns 24 h old at 11-05 00:00
        self.assertEqual(len(self.lines("2026-11-04T23:59:00")), 1)
        self.assertEqual(len(self.lines("2026-11-05T00:01:00")), 2)

    def test_claiming_it_clears_the_line(self):
        self.asks()
        with open(os.path.join(self.repo, "agents/state/asks/2026-10-29-2-datastore.md"), "a") as fh:
            fh.write("claimed: adjutant 2026-11-04T21:00:00\n")
        self.assertEqual(self.lines("2026-11-04T21:10:00"), [])


class Drift(Fixture):
    def build(self):
        self.w("agents/state/overlord.md", overlord())
        self.commit(ago(10), "rows")
        self.w("agents/state/overlord.md", overlord("edited just now"))
        self.w("agents/state/reports/a-done-20261020-1000.md", "# Report\n## Outcome: DONE\n")
        self.w("agents/state/evals/reports/a-done-20261020-1000.verify.md", "PASS\n")
        self.w("agents/state/reports/c-stale-20261024-1000.md", "# Report\n")
        self.w("agents/state/status-requests.md", "# requests\n2026-10-25T10:00 · d-idle · close · report DONE\n"
               "2026-10-24T10:00 · old-one · close · x → ruled: closed 10-25\n")
        self.commit(ago(0), "report + edit")

    def drift(self):
        rc, out = run(self.repo, "drift")
        self.assertEqual(rc, 0)
        return out.strip().split("\n")

    def test_every_kind(self):
        self.build()
        lines = self.drift()
        kinds = {l.split(" · ")[2] for l in lines if " · " in l}
        self.assertEqual(kinds, {"done?", "stale-row", "idle", "answered", "met?", "request"}, lines)
        self.assertEqual(lines[-1], "held back: 0")

    def test_done_reports_found_and_missing(self):
        self.build()
        lines = self.drift()
        a = [l for l in lines if l.startswith("Open · a-done · done?")][0]
        b = [l for l in lines if l.startswith("Open · b-nodone · done?")][0]
        self.assertIn("report found", a); self.assertIn("verify found", a)
        self.assertIn("report missing", b); self.assertIn("verify missing", b)

    def test_stale_idle_answered_met_request(self):
        self.build()
        text = "\n".join(self.drift())
        self.assertIn("Open · c-stale · stale-row", text)
        self.assertNotIn("e-fresh · stale-row", text)
        self.assertIn("Open · d-idle · idle · 10d", text)
        self.assertIn("owner the owner", text)
        self.assertNotIn("e-fresh · idle", text)
        self.assertIn("Asks · #7 · answered", text)
        self.assertNotIn("#8", text); self.assertNotIn("#9", text)
        self.assertIn("· met? · overlord.md:", text)
        self.assertNotIn("2020-01-01", text)  # a past date is no kind on its own (r2)
        self.assertNotIn("2099", text); self.assertNotIn("plain line", text)
        self.assertIn("Requests · d-idle · request", text)
        self.assertNotIn("old-one", text)

    def test_never_writes(self):
        self.build()
        before = subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.drift()
        self.assertEqual(before, subprocess.run(["git", "-C", self.repo, "status", "--porcelain"], capture_output=True, text=True).stdout)

    def test_cap_reports_held_back(self):
        self.build()
        self.w("agents/state/status-requests.md", "".join("2026-10-25T10:00 · r%d · close · x\n" % i for i in range(50)))
        lines = self.drift()
        self.assertEqual(len(lines), 41)
        self.assertRegex(lines[-1], r"^held back: [1-9]")

    def test_live_repo_fast_and_exits_zero(self):
        t = time.time()
        r = subprocess.run([sys.executable, BIN, "drift"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertLess(time.time() - t, 5)
        self.assertRegex(r.stdout.strip().split("\n")[-1], r"^held back: \d+$")


class Writers(Fixture):
    def test_close_moves_row_and_logs(self):
        self.w("agents/state/overlord.md", overlord())
        rc, out = run(self.repo, "close", "a-done", "--outcome", "MERGED r1 (verify 5/5)", "--evidence", "report DONE, verify found",
                      "--report", "reports/a-done-1.md", "--owed", "owner: pick a date")
        self.assertEqual(rc, 0, out)
        t = open(os.path.join(self.repo, "agents/state/overlord.md")).read()
        self.assertNotIn("| `a-done` |", t)
        self.assertIn("- a-done · ", t.split("## Recently closed")[1].split("##")[0])
        self.assertIn("owed from a-done", t.split("## Watching")[1])
        self.assertIn("`b-nodone`", t)  # the others stay
        log = open(os.path.join(self.repo, "agents/state/status.log")).read().strip().split("\n")
        self.assertEqual(log[0].split("\t"), ["ts", "row", "from", "to", "evidence", "rule"])
        f = log[1].split("\t")
        self.assertEqual((f[1], f[2], f[3], f[5]), ("a-done", "open", "closed", "routine"))

    def test_close_unknown_row_fails_without_writing(self):
        self.w("agents/state/overlord.md", overlord())
        rc, _ = run(self.repo, "close", "nope", "--outcome", "x", "--evidence", "y")
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "agents/state/status.log")))

    def test_rule_validated(self):
        self.w("agents/state/overlord.md", overlord())
        self.assertEqual(run(self.repo, "status-log", "r", "open", "blocked", "ev", "--rule", "whim")[0], 2)
        self.assertEqual(run(self.repo, "status-log", "r", "open", "blocked", "ev", "--rule", 'owner:"close the done ones"')[0], 0)


# --- 80-status-owner r2 §2: the live false positives of 2026-10-25, verbatim, each must come out NOT routine ---
LIVE_ASKS = [
    (28, 'the owner 2026-10-01: "i will circle back to 28" — still his, open.'),
    (36, 'the owner 10-02 (MIND session): "Yes to 1 2 and 3 as recommended" — staging approved; **apply pending**'),
    (46, 'GO given; execution waits for the #36 autoMode sitting (arr writes classifier-blocked in subagents) or the owner\'s hand'),
    (48, '**the owner 10-13 ~10:45: "go on the recovery steps"** → executed in the attended session: IPMI `chassis power on` 10:48:37; still to do: BIOS R1/R2'),
    (51, 'household-impact 10-13 16:05 APPROVE WITH CONDITIONS'),
]
LIVE_OPEN = [
    ("40-sonarr-backlog-triage", "**the owner next:** ask #46 settings sitting. **MERGED 10-06.** Apply waits"),
    ("20-proton-egress", "**the owner next:** pick the apply date. **DESIGN MERGED r3 10-06** (verify 6/7)"),
    ("80-hatchery-edition-a", "**the owner next:** DESKTOP Windows test. MERGED 13:40 (PARTIAL by design). Owed: DESKTOP Windows test"),
    ("50-notify-tap-targets", "**alerts-channel tap test PASSED 10-25.** Next: HA sender deploy. MERGED 21:45. Owed: HA/k8s sender deploy"),
    ("20-power-recovery", "**R2 MERGED 10-25 17:2x** (verify 15/0): guard on 18 manifests. Next: guard rollout; owner: DSM standby"),
    ("owed-merged", "**MERGED** r1 — Owed: the sender deploy"),
]
LIVE_WATCH = [
    "- 🖥️ **the owner AT-PC LIST (the owner 10-06):** ~~The sitting~~ **DONE** 10-25\n  - item one still open\n  - item two open\n",
    "- **2026-10-22 Forgejo divergence FIXED 10:0x (LORD):** force-with-lease. Still: confirm the 10-23 06:00 push\n",
    '- **a show "Season Two" consolidation (the owner 2026-10-13) — DONE, three leftovers for the owner\'s hand:** TVDB deleted\n',
    "- Sonarr sweep by 2020-01-01 is waiting on the vendor\n",
]


class RoutineFixtures(Fixture):
    def build(self):
        rows = "".join("| `%s` | 40 | b | sonnet | 2026-10-01 | %s | `reports/%s-*.md` |\n" % (i, st, i) for i, st in LIVE_OPEN)
        asks = "".join("| %d | 2026-10-01 | x | q | f | %s |\n" % (n, a) for n, a in LIVE_ASKS)
        self.w("agents/state/overlord.md", "# Overlord state\n\n## Open initiatives\n\n" + HDR + rows + "\n## Recently closed\n\n- old · 10-01 · MERGED\n\n"
               "## Ask the owner (A2)\n\n" + ASKS + asks + "\n## Watching\n" + "\n".join(LIVE_WATCH) + "\n## Notes to self\n")
        for i, _ in LIVE_OPEN:
            self.w("agents/state/reports/%s-20261020-1000.md" % i, "# Report\n## Outcome: DONE\n")
            self.w("agents/state/evals/reports/%s-20261020-1000.verify.md" % i, "PASS\n")
        self.commit(ago(0), "live-shaped state")

    def test_no_live_false_positive_is_routine(self):
        self.build()
        rc, out = run(self.repo, "drift")
        self.assertEqual(rc, 0)
        routine = [l for l in out.split("\n") if l.endswith("[routine]")]
        self.assertEqual(routine, [], routine)  # not one of the live cases may be applied without the owner
        # the owed-merged row IS surfaced, as ask-first; the owner-next rows (status does not lead with the keyword) are not done? at all
        self.assertTrue(any("owed-merged · done?" in l and l.endswith("[ask-first]") for l in out.split("\n")), out)
        self.assertFalse(any("Asks · #36" in l or "Asks · #46" in l or "Asks · #28" in l for l in out.split("\n")), out)  # open words: never even a candidate
        self.assertTrue(any("Asks · #51" in l and l.endswith("[ask-first]") for l in out.split("\n")), out)
        for l in out.split("\n"):
            if " · met? · " in l:
                self.assertTrue(l.endswith("[ask-first]"), l)

    def test_archive_state_itself_refuses_them(self):
        """The strategist calls archive-state directly, so the refusal must live there too (r1's rehearsal archived #51)."""
        self.build()
        st = os.path.join(self.repo, "agents/state")
        r = subprocess.run([sys.executable, os.path.join(REPO, "agents/bin/archive-state"), "--apply", "--state", st, "--now", "2026-10-25"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        left = open(os.path.join(st, "overlord.md")).read()
        for n, _ in LIVE_ASKS:
            self.assertIn("| %d |" % n, left)
        self.assertNotIn("asks-", r.stdout)

    def test_settled_ask_is_archived_positive_control(self):
        st = os.path.join(self.repo, "agents/state")
        self.w("agents/state/overlord.md", "# Overlord state\n\n## Ask the owner (A2)\n\n" + ASKS + '| 5 | 2026-10-01 | x | q | f | the owner 10-20: "drop it" — dropped |\n\n## Watching\n')
        r = subprocess.run([sys.executable, os.path.join(REPO, "agents/bin/archive-state"), "--apply", "--state", st, "--now", "2026-10-25"], capture_output=True, text=True)
        self.assertIn("asks-2026-10", r.stdout)


class RunDry(unittest.TestCase):
    def test_dry_shows_scope_and_limits(self):
        r = subprocess.run([sys.executable, BIN, "run", "reconcile", "--dry"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        for want in ("--permission-mode dontAsk", "--max-turns 20", "--max-budget-usd 1.5", "--model opus", "Edit(/agents/state/**)"):
            self.assertIn(want, r.stdout)
        self.assertNotIn("dangerously", r.stdout)
        d = subprocess.run([sys.executable, BIN, "run", "daily", "--dry", "--budget", "1.5"], capture_output=True, text=True).stdout
        self.assertIn("--max-turns 30", d); self.assertIn("--max-budget-usd 1.5", d)


if __name__ == "__main__":
    unittest.main()


MISS_ASKS = ("| 36 | 2026-10-10 | settings | the sitting at your PC | f | — |\n"
             "| 44 | 2026-10-10 | settings | second item | f | — |\n"
             "| 360 | 2026-10-10 | other | unrelated | f | — |\n"
             "| 50 | 2026-10-10 | other | open for real | f | — |\n")


class CrossRef(Fixture):
    """The 10-18 miss: the sitting was DONE (struck AT-PC line, spec Log) while ask rows #36/#44 stayed open 7 days."""
    def build(self):
        self.w("agents/state/overlord.md",
               "# Overlord state\n\n## Open initiatives\n\n" + HDR +
               "| `x-init` | 40 | b | sonnet | 2026-10-10 | working | - |\n\n"
               "## Ask the owner (A2)\n\n" + ASKS + MISS_ASKS +
               "\n## Watching\n"
               "- ~~The sitting~~ **DONE 2026-10-18 17:2x by the overmind** - closes #36, #44\n"
               "- #50 stays open, see #360 for context\n\n## Notes to self\n")
        self.w("roadmap/specs/80-agent-framework.md", "# 80\n\n## Log\n- 2026-10-19 sitting held. Closes #50.\n")
        self.commit(ago(7), "rows")

    def drift(self):
        rc, out = run(self.repo, "drift")
        self.assertEqual(rc, 0)
        return out.strip().split("\n")

    def test_done_elsewhere_flagged_with_evidence(self):
        self.build()
        lines = self.drift()
        for n in ("36", "44"):
            l = [x for x in lines if x.startswith("Asks · #%s · done?" % n)]
            self.assertEqual(len(l), 1, lines)
            self.assertIn("overlord.md:", l[0]); self.assertTrue(l[0].endswith("[judge]"), l[0])
        self.assertIn("Asks · #50 · done?", "\n".join(lines))  # spec Log "Closes #50"
        self.assertIn("80-agent-framework.md:", [x for x in lines if "#50 · done?" in x][0])

    def test_word_boundary_and_own_row(self):
        self.build()
        text = "\n".join(self.drift())
        self.assertNotIn("#360 · done?", text)  # #36 must not match inside #360, and 360's own row is no evidence
        self.assertNotIn("x-init · done?", text)

    def test_commit_subject_evidence(self):
        self.build()
        self.w("agents/state/other.md", "x\n")
        self.commit(ago(0), "ask #360 done: applied live")
        text = "\n".join(self.drift())
        self.assertIn("Asks · #360 · done?", text)
        self.assertNotIn("Asks · #36 · done? · commit", text)


BRIEF = ("# Morning brief - 2026-10-26 - tick propose\n**Bottom line:** Two things want you; the rest is quiet.\n_plan 5h 3%_\n"
         "## Moved\n- x\n## Would do / did (close - fix - finish - open)\n- close #36 and #44 (sitting done 10-18)\n"
         "2. restart the heartbeat cronjob\n- *did:* nothing\n## Your three\n1. tap: y\n")


class PushBrief(Fixture):
    def test_message_has_bottom_line_and_would_do(self):
        self.w("agents/state/brief/2026-10-26-morning.md", BRIEF)
        rc, out = run(self.repo, "push-brief", "--dry-run", os.path.join(self.repo, "agents/state/brief/2026-10-26-morning.md"))
        self.assertEqual(rc, 0, out)
        import json
        b = json.loads(out)
        self.assertEqual(b["title"], "Morning brief 2026-10-26")
        self.assertIn("Two things want you", b["message"])
        self.assertIn("Would do: 1) close #36 and #44", b["message"])
        self.assertIn("2) restart the heartbeat cronjob", b["message"])
        self.assertNotIn("Your three", b["message"])
        self.assertEqual(b["data"]["channel"], "info")
        self.assertLessEqual(len(b["message"]), 420)

    def test_long_and_empty_lists(self):
        sys.path.insert(0, os.path.dirname(BIN))
        import importlib.machinery, importlib.util
        spec = importlib.util.spec_from_loader("strat", importlib.machinery.SourceFileLoader("strat", BIN))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        many = "**Bottom line:** b\n## Would do / did\n" + "".join("- item number %d does a rather long thing here today\n" % i for i in range(1, 15)) + "## Your three\n"
        msg = m.brief_push_message(many)
        self.assertLessEqual(len(msg), 420); self.assertRegex(msg, r"\(\+\d+ more\)$")
        self.assertEqual(m.brief_push_message("**Bottom line:** b\n## Would do / did\n- none\n## x\n"), "b · Would do: nothing")
