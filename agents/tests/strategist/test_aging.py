"""Ask aging at the weekly hour (80-review13; ROUTING §7 Aging: a row owned by the owner for 14 days is reshaped or proposed for closing at the
weekly hour). `strategist lint --weekly BRIEF` fails a weekly brief that omits an open *Ask the owner* row older than 14 d from its `## Aged asks`;
`archive-ask` can close such a row on the owner's words. python3 -m unittest discover -s agents/tests/strategist -v"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_strategist import Fixture, run  # noqa: E402

BRIEF_REL = "agents/state/brief/2026-10-28-weekly.md"
ASKS = """# Overlord state

## Open initiatives

## Ask the owner (A2 actions staged, decisions pending)

| # | asked | initiative | what | staged where | answer |
|---|---|---|---|---|---|
| 3 | 2026-10-01 | x | the single-digit one, 27 days | here | |
| 28 | 2026-10-08 | job | the twenty-day one | here | |
| 29 | 2026-10-14 | x | exactly 14 days: not yet | here | |
| 30 | 2026-10-13 | x | fifteen days | here | — |
| 31 | 2026-10-18 | x | ten days | here | |
| 32 | 2026-09-01 | x | answered long ago | here | owner: "done, applied" |
| 33 | 2026-09-20 | x | answer still carries an open word | here | owner: yes, but still waiting on the vendor |
| 34 | someday | x | no readable date | here | |

## Watching
"""
HEAD = "# Weekly hour — 2026-10-28\n**Last week** — x\n## Still want this?\n1. a\n"
TAIL = "## Re-rank\n1. b\n## Reply\n`yes`\n## Decided\n(empty until `apply`)\n"


def brief(aged_lines):
    return HEAD + ("## Aged asks (>14 d)\n" + "\n".join(aged_lines) + "\n" if aged_lines is not None else "") + TAIL


FULL = ["- #33 · 38d · close: the vendor never answered",
        "- #3 · 27d · reshape: the framework stages the exact command so his part is one tap",
        "- #28 · 20d · reshape: the framework drafts it; he says go",
        "- #30 · 15d · close: moot since 10-20"]


class Aged(Fixture):
    def setUp(self):
        super().setUp()
        self.w("agents/state/overlord.md", ASKS)

    def lint(self, text, rel=BRIEF_REL):
        self.w(rel, text)
        return run(self.repo, "lint", "--weekly", rel)

    def test_a_brief_with_no_aged_section_is_flagged_with_the_whole_list_oldest_first(self):
        rc, out = self.lint(brief(None))
        self.assertEqual(rc, 1)
        self.assertIn("no '## Aged asks' section, but 4 open ask(s) are over 14 d: #33 #3 #28 #30", out)
        self.assertEqual(len(out.strip().split("\n")), 1)

    def test_a_brief_covering_every_over_age_ask_passes(self):
        self.assertEqual(self.lint(brief(FULL)), (0, ""))

    def test_an_omitted_ask_is_named(self):
        rc, out = self.lint(brief([l for l in FULL if "#28" not in l]))
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "weekly: over-age ask #28 (20 d) has no line in '## Aged asks'")

    def test_the_boundary_14_days_is_not_aged_15_is(self):
        rc, out = self.lint(brief(FULL))   # #29 (14 d) and #31 (10 d) are not in FULL and need not be
        self.assertEqual(rc, 0, out)
        rc, out = self.lint(brief([l for l in FULL if "#30" not in l]))
        self.assertIn("#30 (15 d)", out)

    def test_a_line_that_says_neither_reshape_nor_close_is_flagged(self):
        rc, out = self.lint(brief([l.replace("reshape:", "maybe:") if "#28" in l else l for l in FULL]))
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "weekly: the '## Aged asks' line for #28 (20 d) says neither 'reshape:' nor 'close:'")

    def test_a_longer_number_does_not_stand_in_for_a_shorter_one(self):
        rc, out = self.lint(brief([l for l in FULL if "#3 " not in l]))   # #33 and #30 remain; "#3" must not match them
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "weekly: over-age ask #3 (27 d) has no line in '## Aged asks'")

    def test_answered_dateless_and_young_rows_are_never_required(self):
        rc, out = self.lint(brief(FULL))
        self.assertNotIn("#32", out); self.assertNotIn("#34", out); self.assertNotIn("#31", out); self.assertNotIn("#29", out)

    def test_age_is_measured_at_the_briefs_own_date(self):
        rel = "agents/state/brief/2026-10-15-weekly.md"   # on 10-15 only #3 (14 d?) and #33 (25 d) had crossed 14 d: #3 asked 10-01 is exactly 14 -> not aged
        rc, out = self.lint(brief(["- #33 · 25d · close: stale"]), rel)
        self.assertEqual((rc, out), (0, ""))
        rc, out = self.lint(brief(None), rel)
        self.assertEqual(rc, 1)
        self.assertIn("1 open ask(s) are over 14 d: #33", out)

    def test_exactly_one_twenty_day_ask(self):
        self.w("agents/state/overlord.md", ASKS.split("| 3 |")[0] + "| 28 | 2026-10-08 | job | the twenty-day one | here | |\n\n## Watching\n")
        rc, out = self.lint(brief(None))
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "weekly: no '## Aged asks' section, but 1 open ask(s) are over 14 d: #28")
        self.assertEqual(self.lint(brief(["- #28 · 20d · reshape: the framework does the rest, he taps"])), (0, ""))
        self.assertEqual(self.lint(brief(["- #28 · 20d · close: moot"])), (0, ""))

    def test_no_aged_asks_needs_no_section(self):
        self.w("agents/state/overlord.md", ASKS.split("| 3 |")[0] + "| 31 | 2026-10-18 | x | ten days | here | |\n\n## Watching\n")
        self.assertEqual(self.lint(brief(None)), (0, ""))

    def test_a_missing_brief_fails_and_plain_lint_is_unaffected(self):
        rc, out = run(self.repo, "lint", "--weekly", "agents/state/brief/none-weekly.md")
        self.assertEqual(rc, 1)
        self.assertIn("no brief at", out)
        rc, out = run(self.repo, "lint")   # the fixture has no arc/priorities/next/threads: lint complains of those, never of the weekly brief
        self.assertNotIn("weekly", out)

    def test_the_section_title_may_carry_a_gloss_and_any_case(self):
        t = brief(FULL).replace("## Aged asks (>14 d)", "## aged ASKS — ROUTING §7")
        self.assertEqual(self.lint(t), (0, ""))

    def test_ask_with_blank_answer_is_open_but_a_closing_answer_is_not(self):
        self.w("agents/state/overlord.md", ASKS.replace("| 28 | 2026-10-08 | job | the twenty-day one | here | |", '| 28 | 2026-10-08 | job | the twenty-day one | here | owner: "yes, done" |'))
        rc, out = self.lint(brief([l for l in FULL if "#28" not in l]))
        self.assertEqual((rc, out), (0, ""))   # answered: a closing candidate for drift, not an aging one


class PromptPins(unittest.TestCase):
    """The rules this build added to agents/prompts/strategist.md, pinned so a later trim to the 10000 B cap cannot drop one unseen."""
    P = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../prompts/strategist.md"), encoding="utf-8").read()

    def test_size_under_the_cap(self):
        self.assertLessEqual(len(self.P.encode("utf-8")), 13000)   # 80-strategist-charter brief: 9,992 B + 25 %; detail goes to docs/strategist-charter.md

    def test_the_charter_rules_are_in_the_text(self):   # the owner 2026-10-29: state true, consulted on every change, direction
        for want in ("every spec's `Status:` line", "`spec-confirm NN --evidence", "(not 80: the overmind's)", "`Recorded` lines",
                     "`strategist direction`", "`## Direction`", "`G<n> (inferred)`", "recommend; the owner picks"):
            self.assertIn(want, self.P)

    def test_the_guidance_rules_are_in_the_text(self):   # 80-strategist-active: recommends never decides; said once; default channel costs no turn; no loops
        for want in ("**Guidance**", "unblocks: … · evidence:", "`guided <item>`", "a now/on deck swap is silent", "`next.md` `hold`", "`(nobody)` rows",
                     "dated item due ≤24 h", "≤3 a day", "`guidance: <due|unowned|top> · <item>`", "Never to the coordinator", "print only `·`", "You answer only modes and `fit?`"):
            self.assertIn(want, self.P)

    def test_the_rules_are_in_the_text(self):
        for want in ("`strategist spec-status <id> --status", "never any other spec edit", "or a spec except by `spec-status`",   # specs stay true
                     "`## Aged asks`", "`lint --weekly <that brief>`", "reshape: <framework action", "`· close: <why>`", "archive-ask <n> … --rule 'owner:",             # ask aging
                     "`strategist arc --write --roadmap`"):                                                                                    # the generated table
            self.assertIn(want, self.P)
        self.assertNotIn("Never edit a spec", self.P)


if __name__ == "__main__":
    unittest.main()
