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
        self.assertLessEqual(os.path.getsize(os.path.join(AG, "prompts/adjutant.md")), 6656)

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
