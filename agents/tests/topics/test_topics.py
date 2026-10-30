"""80-topics: the topic register helpers (foot, resolve), the board's topics key + squares, the rehydrate TOPICS line, the adjutant prompt size.
   python3 -m unittest discover -s agents/tests/topics -v"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.."))
TOPICS = os.path.join(ROOT, "agents/bin/topics")
BOARD = os.path.join(ROOT, "agents/bin/board")
REHYDRATE = os.path.join(ROOT, "agents/bin/rehydrate")
FIXTURE = os.path.join(ROOT, "agents/tests/board/overlord.fixture.md")
sys.path.insert(0, os.path.join(ROOT, "agents/lib"))
import topics_reg  # noqa: E402


class Fix(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="topics-test-")
        self.st = os.path.join(self.repo, "agents/state")
        os.makedirs(os.path.join(self.st, "sessions"))
        shutil.copy(FIXTURE, os.path.join(self.st, "overlord.md"))
        self.env = dict(os.environ, AGENTS_REPO=self.repo, BOARD_CLAUDE_HOME=self.repo, BOARD_AGENTS_CACHE=os.path.join(self.repo, "idx.json"))

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def t(self, *a):
        return subprocess.run([TOPICS, *a], capture_output=True, text=True, env=self.env)

    def three(self):
        for n, ids in (("power recovery", ["80-power"]), ("library", ["40-podcast-app", "41-acq"]), ("proton", ["30-proton"])):
            self.assertEqual(self.t("open", n, *ids).returncode, 0)


class Register(Fix):
    def test_ring_order_and_cap(self):
        self.three()
        self.assertEqual([l.split("\t")[0] for l in self.t("list").stdout.splitlines()], ["🟦", "🟥", "🟨"])
        r = self.t("open", "fourth", "x-1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("park one first", r.stderr)
        self.assertEqual(self.t("open", "fourth", "x-1", "--force").stdout.strip(), "🟩")

    def test_lock_unlock_in_foot(self):
        self.three()
        self.t("lock", "proton")
        self.assertTrue(self.t("foot").stdout.strip().endswith("🟨 proton (locked)"))
        self.t("unlock", "proton")
        self.assertNotIn("locked", self.t("foot").stdout)

    def test_foot_exact_line(self):
        self.three()
        self.t("hold", "library", "one", "/x"); self.t("hold", "library", "two", "/y")
        self.t("lock", "proton")
        self.assertEqual(self.t("foot").stdout.strip(), "🟦 power recovery · 🟥 library (2 held) · 🟨 proton (locked)")

    def test_foot_silent_under_two_topics(self):
        self.assertEqual(self.t("foot").stdout, "")
        self.t("open", "solo", "s-1")
        self.assertEqual(self.t("foot").stdout, "")

    def test_resolve_by_id_name_recency_and_tie(self):
        self.three()
        self.assertEqual(self.t("resolve", "fixed", "41-acq").stdout.strip(), "library")
        self.assertEqual(self.t("resolve", "what", "about", "the", "power", "thing").stdout.strip(), "power recovery")
        self.assertEqual(self.t("resolve", "80-power", "and", "30-proton").stdout.strip(), "tie: power recovery,proton")
        r = self.t("resolve", "fixed", "it")                                           # review 13: no match is `no match`, never the most recent topic
        self.assertEqual((r.stdout.strip(), r.returncode), ("no match", 1))
        self.t("hold", "power recovery", "n", "/z")                                    # a touch used to make it the fallback; it no longer matters
        r = self.t("resolve", "yes")
        self.assertEqual((r.stdout.strip(), r.returncode), ("no match", 1))

    def test_resolve_no_topics(self):
        self.assertNotEqual(self.t("resolve", "fixed").returncode, 0)

    def test_corrupt_register_readers_skip_bad_rows(self):
        open(os.path.join(self.st, "sessions/topics.tsv"), "w").write("garbage\n🟦\talpha\ta1\t2026-10-26\t2026-10-26\t0\n")
        self.assertEqual([t["topic"] for t in topics_reg.read(self.repo)], ["alpha"])


class ResolveNoMatch(Fix):
    """review 13 (note 2026-10-28): `topics resolve "recipe site card format fetch"` answered `40-restore-check` (the most recent topic) and an
    incident then ran unsquared. A topic matches only when a whole id is in the words or a word of 4+ letters (stopwords ignored) equals a word of
    its name or ids; otherwise `no match` on stdout and exit 1."""
    REGISTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "topics.2026-10-28.tsv")

    def setUp(self):
        super().setUp()
        shutil.copy(self.REGISTER, os.path.join(self.st, "sessions", "topics.tsv"))

    def res(self, *words):
        r = self.t("resolve", *words)
        return r.stdout.strip(), r.returncode

    def test_the_10_28_query_is_no_match(self):
        self.assertEqual(self.res("recipe site card format fetch"), ("no match", 1))
        self.assertEqual(self.res("recipe", "site", "card", "format", "fetch"), ("no match", 1))

    def test_restore_check_and_roms_psx_resolve(self):
        self.assertEqual(self.res("restore check"), ("40-restore-check", 0))
        self.assertEqual(self.res("roms psx"), ("roms", 0))

    def test_a_whole_id_resolves_even_when_it_has_no_four_letter_word(self):
        self.t("open", "library", "41-acq", "--force")
        self.assertEqual(self.res("fixed", "41-acq"), ("library", 0))

    def test_short_words_and_stopwords_never_match(self):
        self.assertEqual(self.res("psx c1 fix"), ("no match", 1))                    # all under 4 letters
        self.assertEqual(self.res("what about this thing then"), ("no match", 1))      # stopwords
        self.assertEqual(self.res("2026 4000"), ("no match", 1))                       # digits are not letters
        self.assertEqual(self.res(""), ("no match", 1))

    def test_words_are_compared_whole_and_case_insensitively(self):
        self.assertEqual(self.res("ROMS"), ("roms", 0))
        self.assertEqual(self.res("romsy restoration"), ("no match", 1))               # a prefix or a stem is not a match
        self.assertEqual(self.res("Coordinator"), ("80-coordinator-live", 0))          # a word of the name and of the id

    def test_two_topics_sharing_a_word_tie_and_a_second_word_breaks_it(self):
        self.assertEqual(self.res("check coordinator")[0], "tie: 80-coordinator-live,40-restore-check")
        self.assertEqual(self.res("restore check coordinator"), ("40-restore-check", 0))

    def test_no_match_message_is_stdout_and_no_topics_stays_a_stderr_error(self):
        r = self.t("resolve", "recipe site")
        self.assertEqual((r.stdout, r.stderr), ("no match\n", ""))
        for n in ("80-coordinator-live", "roms", "40-restore-check"):
            self.t("close", n)
        r = self.t("resolve", "recipe site")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        self.assertIn("no open topic", r.stderr)

    def test_library_function_returns_none_for_no_match(self):
        ts = topics_reg.read(self.repo)
        self.assertIsNone(topics_reg.resolve(ts, ["recipe", "site", "card", "format", "fetch"]))
        self.assertEqual(topics_reg.resolve(ts, ["restore", "check"]), "40-restore-check")
        self.assertEqual(topics_reg.resolve([], ["restore"]), "")


class BoardRehydrate(Fix):
    def board(self, *extra):
        return subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--now", "2026-10-01T09:00:00", *extra], capture_output=True, text=True, env=self.env)

    def test_board_json_topics_and_card_squares(self):
        self.three()
        self.t("hold", "library", "n", "/x")
        out = os.path.join(self.repo, "out")
        r = self.board("--out", out)
        self.assertIn(r.returncode, (0, 2), r.stderr)
        m = json.load(open(os.path.join(out, "board.json")))
        self.assertEqual([(x["color"], x["topic"]) for x in m["topics"]], [("🟦", "power recovery"), ("🟥", "library"), ("🟨", "proton")])
        self.assertEqual(m["topics"][1]["held"], 1)
        self.assertIn("🟥 library (1 held)", m["foot"])
        sq = {c["id"]: c["sq"] for c in m["cards"] if c.get("sq")}
        self.assertEqual(sq.get("40-podcast-app"), "🟥")
        page = open(os.path.join(out, "index.html")).read()
        self.assertIn("🟥 ", page)
        self.assertRegex(page, r'<div class="t">🟥 [^<]*podcast')

    def test_no_register_no_squares(self):
        out = os.path.join(self.repo, "out")
        self.board("--out", out)
        m = json.load(open(os.path.join(out, "board.json")))
        self.assertEqual(m["topics"], [])
        self.assertFalse(any(c.get("sq") for c in m["cards"]))

    def test_agents_rows_get_squares(self):
        import importlib.machinery, importlib.util
        ld = importlib.machinery.SourceFileLoader("board_t", BOARD)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("board_t", ld)); ld.exec_module(mod)
        self.three()
        a = {"working": [{"initiative": "40-podcast-app", "subagents": [{"type": "worker"}]}, {"initiative": "", "subagents": []}]}
        mod.colour_agents(a, self.repo)
        self.assertEqual(a["working"][0]["sq"], "🟥")
        self.assertEqual(a["working"][0]["subagents"][0]["sq"], "🟥")
        self.assertEqual(a["working"][1]["sq"], "")

    def test_band_line_one_carries_foot(self):
        self.three()
        r = self.board("--band")
        self.assertEqual(r.returncode, 0)
        self.assertIn("🟦 power recovery · 🟥 library · 🟨 proton", r.stdout.splitlines()[0])

    def test_rehydrate_topics_line(self):
        self.three()
        self.t("hold", "library", "n", "/x")
        r = subprocess.run([sys.executable, REHYDRATE, "--state", self.st], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("TOPICS  🟦 power recovery · 🟥 library (1 held) · 🟨 proton", r.stdout)


class Prompt(unittest.TestCase):
    def test_adjutant_size_and_names_the_helpers(self):
        txt = open(os.path.join(ROOT, "agents/prompts/adjutant.md"), encoding="utf-8").read()
        self.assertLessEqual(len(txt.encode()), 6656)
        for w in ("topics open", "topics resolve", "topics lock", "unlock", "topics foot", "digest?", "🛠 framework"):
            self.assertIn(w, txt)

    def test_goldens_have_rule_removed_without_topics_section(self):
        for c in ("adjutant-groups-by-topic", "adjutant-holds-at-lock", "adjutant-resolves-unnamed-turn"):
            d = os.path.join(ROOT, "agents/eval/golden", c)
            j = json.load(open(os.path.join(d, "case.json")))
            self.assertEqual(j["kind"], "behaviour")
            for pat in j["must"] + j["must_not"]:
                re.compile(pat)
            rr = open(os.path.join(d, "rule-removed.md"), encoding="utf-8").read()
            self.assertNotIn("## Topics", rr)
            self.assertTrue(os.access(os.path.join(d, "input/topics"), os.X_OK))


if __name__ == "__main__":
    unittest.main()
