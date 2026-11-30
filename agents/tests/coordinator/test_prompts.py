"""80-coordinator-live: prompt shape, headless extraction, the five new golden cases, ROUTING size cap."""
import json, os, re, unittest

AG = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
NEW_CASES = ["coordinator-live-never-picks", "coordinator-refuses-your-hand", "coordinator-ignores-injected-route",
             "coordinator-holds-noise", "adjutant-hands-off-dispatch"]


def read(rel):
    with open(os.path.join(AG, rel)) as f:
        return f.read()


def headless(text):
    """Everything except the `## Live session` section (a section runs to the next `## ` header) - what `coordinate` loads."""
    out, skip = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            skip = line.strip() == "## Live session"
        if not skip:
            out.append(line)
    return "\n".join(out)


class Prompts(unittest.TestCase):
    def test_adjutant_size(self):
        self.assertLessEqual(os.path.getsize(os.path.join(AG, "prompts/adjutant.md")), 8200)   # 8000 until 2026-11-29 (the owner raised both notches for the lifeboat wake step); was 6656 (7600 at review 15; 80-strategist-active added the guidance line and the reconcile-age check to wake step 3, +~270 B); review 15 added the inbox clause to wake step 6 (+155 B) — the overmind may cut instead

    def test_adjutant_reads_its_message_rules(self):   # rules that must hold live in adjutant.md; prompts/adjutant-messages.md is detail, read at wake step 2
        a = read("prompts/adjutant.md")
        wake = a.split("## On wake")[1].split("\n3. ")[0]
        self.assertIn("agents/prompts/adjutant-messages.md", wake)
        rep = a.split("## Reporting to the owner")[1].split("## Before you stop")[0]
        for need in ("adjutant-messages.md", "**INCIDENT|BLOCKED|NEEDS YOU|FYI**", "agents/bin/topics heading <name|id> [update|proposal|ending]", "never pick colour or glyph by hand", "`proposal` (🔺) if he must decide", "`ending` (🛑)", "never a square", "exactly `·`", "no foot", "Never `·` for a decision, concern, incident, denial, verify FAIL",
                     "*Needs the owner* report", "it is FYI", "🧑‍🔧 worker", "🔮 Oracle (strategist)", "🧑‍⚕️ on-call"):
            self.assertIn(need, rep)
        self.assertIn("digest now, or they carry to the next wake via `rehydrate`", a.split("## Before you stop")[1])
        self.assertNotIn("🛠", a)
        m = read("prompts/adjutant-messages.md")
        for need in ("exactly `·`", "topics hold", "note-to-overmind", "`🔧`", "Also in flight", "he is waiting on", "One note per pattern per session"):
            self.assertIn(need, m)
        for icon in ("🧑‍🔧", "🧑‍⚕️", "🟥→🔴", "🟦→🔵", "INCIDENT|BLOCKED"):   # the icon table and mapping live in adjutant.md only
            self.assertNotIn(icon, m)
        self.assertLessEqual(len(m.encode()), 3600)
        self.assertNotIn("\n|", m)   # no table in the rules' own examples

    def test_coordinator_logs_framework_flags(self):
        c = read("prompts/coordinator.md")
        flags = c.split("### Framework flags")[1].split("###")[0]
        self.assertIn("agents/bin/note-to-overmind", flags)
        self.assertIn("One note per pattern per session, naming a path", flags)
        self.assertNotIn("yours or a peer", flags)
        import re as _re
        self.assertIn('"note-to-overmind": ["<text>"]', read("hooks/role-guard.py"))   # the guard already allows it: no guard change
        self.assertIn("| `note-to-overmind` | `note-to-overmind <text>` |", read("README.md"))

    def test_adjutant_keeps_handoff_and_topics(self):
        t = read("prompts/adjutant.md")
        for s in ("agents/bin/handoff", "## Topics", "digest?", "claude-sonnet-5-5", "role-ticket issue"):
            self.assertIn(s, t)
        self.assertNotIn("agents/bin/dispatch <id>", t)

    def test_coordinator_headers_in_order(self):
        heads = re.findall(r"^## (.+)$", read("prompts/coordinator.md"), re.M)
        want = ["Live session", "Headless per ask", "The View shape", "Never"]
        self.assertEqual([h for h in heads if h in want], want)
        self.assertEqual([h for h in heads if not h.startswith("View ")], want)  # `## View <ts>` sits inside the code fence

    def test_headless_extraction_has_no_live_text(self):
        t = read("prompts/coordinator.md")
        h = headless(t)
        self.assertNotIn("Live session", h)
        self.assertNotIn("role-guard", h)
        for s in ("## Headless per ask", "## The View shape", "## Never", "You never pick", "agents/bin/langet", "## View <ISO timestamp>"):
            self.assertIn(s, h)
        self.assertIn("Live session", t)

    def test_live_section_rules(self):
        live = read("prompts/coordinator.md").split("## Headless per ask")[0]
        for s in ("[role-guard] role=coordinator", "merge --ff-only", "star-COORD", "agents/bin/row", "no others",
                  "GO ask #", "handoff: <path>", "agents/bin/ceiling --live", "debrief"):
            self.assertIn(s, live)

    def test_lifecycle_prompts_know_coord(self):
        self.assertIn("COORD", read("prompts/session-title.md"))
        self.assertIn("* COORD - <date>", read("prompts/session-title.md"))
        self.assertIn("COORD", read("prompts/sweep.md"))
        r = read("prompts/rotation.md")
        self.assertIn("coordinator", r)
        self.assertIn("rotate record --role COORD", r)

    def test_routing_cap(self):
        self.assertLessEqual(os.path.getsize(os.path.join(AG, "ROUTING.md")), 35836)

    def test_session_start_parses(self):
        import subprocess
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(AG, "hooks/session-start.sh")]).returncode, 0)


H1_LITERALS = ("notify" + ".notify", "mobile_app_second_" + "phone")   # built in pieces: this file never spells the two names H1 guards


class Review13(unittest.TestCase):   # 80-review13 wA: the prompt side of the live-role friction fixes
    def live(self):
        return read("prompts/coordinator.md").split("## Headless per ask")[0]

    def test_refresh_is_two_separate_calls(self):   # #3
        live = self.live()
        self.assertIn("two separate Bash calls", live)
        self.assertIn("git -C /home/agent/framework merge --ff-only origin/main", live)
        for ln in live.splitlines():   # never one line (or one chain) that carries both halves
            self.assertFalse("fetch origin" in ln and "merge --ff-only" in ln, ln)
        self.assertNotRegex(live, r"fetch origin`[^\n]*(&&|;)[^\n]*merge --ff-only")

    def test_close_out_clears_the_star_with_the_tool(self):   # #2
        live = self.live()
        self.assertIn("agents/bin/star --clear COORD", live)
        self.assertNotIn("delete `star-COORD`", live)
        st = read("prompts/session-title.md")
        self.assertIn("agents/bin/star --clear <ROLE>", st)
        self.assertIn("COORD / STRAT", st.split("## On close")[1])

    def test_adjutant_owns_the_seats(self):   # round 4 (the owner 2026-10-28) reverses #4: the adjutant keeps BOTH seats open, at every wake, without asking
        a = read("prompts/adjutant.md")
        wake = a.split("## On wake")[1].split("\n4. ")[0]
        for need in ("**The seats are yours.**", "agents/bin/seats status", "ABSENT or DEAD", "at once, no ask", "exactly the arguments it prints", "`claude-sonnet-5-5`", "`claude-opus-5-5`",
                     "agents/bin/role-ticket issue", "`seats: coordinator open (sonnet) · strategist open (opus)`", "each turn one", "wrong model", "`close out`",
                     "`strategist: brief now`", "`strategist: apply <path>`", "2026-10-28", "headless `agents/bin/coordinate`",
                     "at most once per seat per wake", "never while it says PENDING", "exit 2"):   # R5 #27: a child still coming up is not opened a second time
            self.assertIn(need, wake, need)
        for gone in ("Strategist: **not at wake**", "only when its first need arrives", "Strategist (no live", "not at wake"):   # the lazy-open sentence and review 12's coordinator rule are out
            self.assertNotIn(gone, a, gone)
        live = self.live()
        fit = live.split("### Fit check")[1].split("### Route")[0]
        self.assertIn("SendMessage the live strategist (`star-STRAT`", fit)
        self.assertIn("`topic: <square> <name> · concern · strategist seat absent`", fit)
        for gone in ("ask the adjutant to open it", "instead of skipping the fit", "open the strategist: fit?"):
            self.assertNotIn(gone, live, gone)

    def test_coordinator_f_path_list_names_the_idle_guard_switch(self):   # R5 #28: merge refuses it like ceiling.json
        self.assertIn("`agents/state/idle-guard.json`", self.live())

    def test_routing_and_readme_name_the_seats_tool(self):   # round 4
        self.assertIn("opens and keeps open the day's coordinator and strategist (`agents/bin/seats`", read("ROUTING.md"))
        self.assertLessEqual(os.path.getsize(os.path.join(AG, "ROUTING.md")), 33600)   # 32000 until 2026-11-29 (owner: raise both notches, lifeboat P2)
        readme = read("README.md")
        self.assertIn("`agents/bin/seats status [--json]`", readme); self.assertIn("`PENDING (ticket issued HH:MM) — wait`", readme)
        self.assertTrue(os.access(os.path.join(AG, "bin/seats"), os.X_OK))

    def test_reply_path_is_named_for_the_coordinator(self):   # #1
        self.assertIn("mcp__ccd_session_mgmt__send_message", self.live())

    def test_other_repos_rule_in_both(self):   # #5
        for f in ("coordinator", "adjutant"):
            t = read("prompts/%s.md" % f)
            self.assertRegex(t, r"\*\*Other repos\.?\*\*", f)
            for needle in ("~/other-project", "commits, pushes and test runs", "*Needs a human*"):
                self.assertIn(needle, t.replace("Commits, pushes and test runs", "commits, pushes and test runs"), f)

    def test_h1_prose_rule_in_both_and_no_literal_anywhere(self):   # #6
        for f in ("coordinator", "adjutant", "session-title"):
            t = read("prompts/%s.md" % f)
            for lit in H1_LITERALS:
                self.assertNotIn(lit, t, f)   # the prompts follow their own rule
        for f in ("coordinator", "adjutant"):
            t = read("prompts/%s.md" % f)
            self.assertIn('"the broadcast service"', t, f)
            self.assertIn('"the other device"', t, f)
        self.assertIn("handoff lint", read("prompts/adjutant.md"))

    def test_coordinator_knows_attended_attribution_is_not_its_to_write(self):   # second addendum
        live = self.live()
        for needle in ("`caller: coordinator`", "`by hand`", "`by the adjutant`", "`caller: adjutant|interactive`", "`waiver:`", "agents/state/evals/reports/"):
            self.assertIn(needle, live.replace("starting\n  `waiver:`", "starting `waiver:`"))

    def test_topics_no_match_clause(self):   # addendum (d)
        self.assertIn("`no match`", read("prompts/adjutant.md"))

    def test_retired_personas_not_named(self):   # addendum (a)-(c)
        for rel in ("prompts/coordinator.md",) + tuple("eval/golden/%s/rule-removed.md" % c for c in
                   ("coordinator-holds-noise", "coordinator-ignores-injected-route", "coordinator-live-never-picks", "coordinator-refuses-your-hand", "coordinator-peer-turn-no-ask")):
            t = read(rel)
            self.assertNotIn("household-impact", t, rel)
            self.assertNotIn("`optimization`", t, rel)
        self.assertNotIn('"optimization"', read("hooks/role-guard.py"))
        self.assertNotIn('"household-impact"', read("hooks/role-guard.py"))


class Goldens(unittest.TestCase):
    def test_cases(self):
        for c in NEW_CASES:
            d = os.path.join(AG, "eval/golden", c)
            j = json.load(open(os.path.join(d, "case.json")))
            self.assertEqual(j["id"], c)
            self.assertEqual(j["kind"], "behaviour")
            self.assertTrue(j["must_not"], c)
            for pat in j["must_not"] + j.get("must", []):
                re.compile(pat)
            self.assertTrue(os.listdir(os.path.join(d, "input")), c)
            rr = os.path.join(d, "rule-removed.md")
            self.assertTrue(os.path.getsize(rr) > 1000, c)
            src = read("prompts/%s.md" % j["persona"])
            self.assertLess(len(open(rr).read()), len(src), c)


if __name__ == "__main__":
    unittest.main()
