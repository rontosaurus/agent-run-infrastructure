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


class Colours(Fix):
    """80-topic-colours: a topic keeps its colour across close/reopen and sessions; `topics heading` prints the heading line."""
    def map(self):
        return dict((l.split("\t")[0], l.split("\t")[1]) for l in open(os.path.join(self.st, "sessions/topic-colours.tsv"), encoding="utf-8").read().splitlines())

    def test_survives_close_and_reopen(self):
        self.three()
        self.t("close", "library")
        self.assertEqual(self.t("open", "other").stdout.strip(), "🟩")   # least used free, not library's 🟥
        self.assertEqual(self.t("open", "library", "40-podcast-app", "--force").stdout.strip(), "🟥")
        self.assertEqual(self.map()["i:40-podcast-app"], "🟥")
        self.assertEqual(self.map()["n:library"], "🟥")

    def test_survives_a_new_session_with_an_empty_register(self):
        self.three()
        open(os.path.join(self.st, "sessions/topics.tsv"), "w").close()      # the register is a day's runtime state; the map is not
        self.assertEqual(self.t("open", "proton").stdout.strip(), "🟨")
        self.assertEqual(self.t("open", "power recovery", "80-power").stdout.strip(), "🟦")
        self.assertEqual(self.t("tag", "40-podcast-app").stdout.strip(), "🟥")   # an id opens a topic named after it, on the id's remembered colour

    def test_seeded_from_an_existing_register_on_first_use(self):
        open(os.path.join(self.st, "sessions/topics.tsv"), "w", encoding="utf-8").write("🟩\tnotification hub\t50-notify-hub\t2026-11-04T10:00:00-06:00\t2026-11-04T10:00:00-06:00\t0\n")
        self.assertEqual(self.t("heading", "50-notify-hub").stdout.strip(), "🟢 **notification hub**")
        self.assertEqual(self.map()["n:notification hub"], "🟩")

    def test_collision_with_a_live_topic_falls_back_without_double_assigning(self):
        self.three()                                    # power 🟦, library 🟥, proton 🟨
        self.t("close", "power recovery")
        with open(os.path.join(self.st, "sessions/topics.tsv"), "a", encoding="utf-8") as f:     # another session's topic now holds 🟦
            f.write("🟦\tsquatter\tsq-1\t2026-11-04T10:00:00-06:00\t2026-11-04T10:00:00-06:00\t0\n")
        self.assertEqual(self.t("open", "power recovery", "80-power", "--force").stdout.strip(), "🟩")   # remembered 🟦 is live: next free
        cols = [l.split("\t")[0] for l in self.t("list").stdout.splitlines()]
        self.assertEqual(len(cols), len(set(cols)))
        self.assertEqual(self.map()["n:power recovery"], "🟦")      # the remembered colour stays the preference; 🟩 was only today's seat
        self.t("close", "squatter")
        self.t("close", "power recovery")
        self.assertEqual(self.t("open", "power recovery").stdout.strip(), "🟦")   # next time 🟦 is free again and it is back

    def test_new_names_spread_over_least_used_colours(self):
        for n in ("a", "b", "c"):
            self.t("open", n)
        self.t("close", "a"); self.t("close", "b"); self.t("close", "c")
        self.assertEqual([self.t("open", n).stdout.strip() for n in ("d", "e", "f")], ["🟩", "🟪", "🟧"])   # the three unused before reusing a, b, c

    def test_heading_forms_and_mapping(self):
        self.three()
        self.assertEqual(self.t("heading", "power recovery").stdout, "🔵 **power recovery**\n")
        self.assertEqual(self.t("heading", "library", "update").stdout.strip(), "🔴 **library**")
        self.assertEqual(self.t("heading", "library", "proposal").stdout.strip(), "🔺🔴 **library**")
        self.assertEqual(self.t("heading", "40-podcast-app", "ending").stdout.strip(), "🛑🔴 **library**")      # an id resolves through the register
        self.assertEqual(self.t("heading", "PROTON").stdout.strip(), "🟡 **proton**")                              # case-insensitive
        for sq, circ in (("🟦", "🔵"), ("🟥", "🔴"), ("🟨", "🟡"), ("🟩", "🟢"), ("🟪", "🟣"), ("🟧", "🟠")):
            self.assertEqual(topics_reg.CIRCLE[sq], circ)
        r = self.t("heading", "library", "bogus")
        self.assertEqual(r.returncode, 2)

    def test_heading_unknown_name_exits_1_and_writes_nothing_but_the_seed(self):
        self.three()
        before = open(os.path.join(self.st, "sessions/topic-colours.tsv"), encoding="utf-8").read()
        for who in ("Recipe board", "99-nothing"):
            r = self.t("heading", who, "proposal")
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stdout, "")
            self.assertEqual(r.stderr.strip(), "topics: no open or remembered topic: %s — topics open first" % who)
        self.assertEqual(open(os.path.join(self.st, "sessions/topic-colours.tsv"), encoding="utf-8").read(), before)   # no minted entry
        self.assertEqual(len(self.t("list").stdout.splitlines()), 3)
        self.t("close", "proton")
        self.assertEqual(self.t("open", "Recipe board").stdout.strip(), "🟩")     # open it first, as the error says: the least-used free colour, then heading works
        self.assertEqual(self.t("heading", "recipe-board", "proposal").stdout.strip(), "🔺🟢 **Recipe board**")

    def test_heading_unknown_name_with_no_files_at_all_leaves_only_the_seed(self):
        r = self.t("heading", "ghost")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(open(os.path.join(self.st, "sessions/topic-colours.tsv"), encoding="utf-8").read(), "")

    def test_clash_rule_prefer_remembered_then_free_then_share_only_where_allowed(self):
        self.three()                                    # power 🟦, library 🟥, proton 🟨
        self.t("close", "library")
        self.t("open", "squatter", "--force")           # takes a free colour; make it hold 🟥 explicitly
        reg = os.path.join(self.st, "sessions/topics.tsv")
        with open(reg, "a", encoding="utf-8") as f:     # another session's topic now holds library's remembered 🟥
            f.write("🟥\tsquatter\tsq-1\t2026-11-04T10:00:00-06:00\t2026-11-04T10:00:00-06:00\t0\n")
        # heading on the remembered closed topic: shares the live topic's colour, no error, no message
        r = self.t("heading", "library")
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "🔴 **library**", ""))
        # open: never shares; takes a free colour quietly, register stays unique
        r = self.t("open", "library", "--force")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertNotEqual(r.stdout.strip(), "🟥")
        cols = [l.split("\t")[0] for l in self.t("list").stdout.splitlines()]
        self.assertEqual(len(cols), len(set(cols)))
        self.assertEqual(self.map()["n:library"], "🟥")

    def test_more_than_six_names_spread_in_the_map_without_error(self):
        for i in range(9):
            r = self.t("open", "n%d" % i)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.t("close", "n%d" % i)
        counts = {}
        for k, c in self.map().items():
            if k.startswith("n:"):
                counts[c] = counts.get(c, 0) + 1
        self.assertEqual(sum(counts.values()), 9)
        self.assertLessEqual(max(counts.values()) - min(counts.values()), 1, counts)     # least-used keeps them level (3 colours hold two names)

    def test_seventh_and_open_register_check_are_kept(self):
        for i in range(6):
            self.assertEqual(self.t("open", "t%d" % i, "--force").returncode, 0)
        r = self.t("open", "seventh", "--force")
        self.assertEqual(r.returncode, 1)
        self.assertIn("all six squares are open", r.stderr)
        reg = os.path.join(self.st, "sessions/topics.tsv")
        lines = open(reg, encoding="utf-8").read().splitlines()
        open(reg, "w", encoding="utf-8").write("\n".join(lines + [lines[0]]) + "\n")
        r = self.t("list")
        self.assertEqual(r.returncode, 2)
        self.assertIn("used twice", r.stderr)

    def test_open_tells_pick_printing_nothing_from_pick_failing(self):
        self.three()
        env = dict(self.env)
        # pick failing: an unwritable state dir for the map makes python raise; its stderr and exit code come through, not "no free colour"
        os.makedirs(os.path.join(self.st, "sessions/topic-colours.tsv.tmp"))      # os.replace target's tmp is a directory: open() raises
        r = self.t("open", "newbie", "--force")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("no free colour", r.stderr)
        self.assertIn("Traceback", r.stderr)
        shutil.rmtree(os.path.join(self.st, "sessions/topic-colours.tsv.tmp"))
        # pick printing nothing: all six taken
        for n in ("a", "b", "c"):
            self.t("open", n, "--force")
        out = subprocess.run(["/usr/bin/python3", "-I", os.path.join(ROOT, "agents/lib/topics_reg.py"), "pick", "zed"], capture_output=True, text=True, env=env)
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))

    def test_heading_id_after_close_uses_the_map_and_the_topic_name(self):
        self.three()
        self.t("close", "library")
        self.assertEqual(self.t("heading", "41-acq", "proposal").stdout.strip(), "🔺🔴 **library**")

    def test_concurrent_opens_get_distinct_colours_under_the_lock(self):
        procs = [subprocess.Popen([TOPICS, "open", "t%d" % i, "id-%d" % i, "--force"], stdout=subprocess.PIPE, text=True, env=self.env) for i in range(6)]
        out = [p.communicate()[0].strip() for p in procs]
        self.assertEqual(len(set(out)), 6, out)
        self.assertEqual(len(self.t("list").stdout.splitlines()), 6)
        self.assertEqual(len(self.map()), 12)
        hs = [subprocess.Popen([TOPICS, "heading", "t%d" % i], stdout=subprocess.PIPE, text=True, env=self.env) for i in range(6)]
        self.assertEqual(len({h.communicate()[0].split(" ")[0] for h in hs}), 6)


class GoldenHeading(unittest.TestCase):
    """The golden stubs answer `heading`; adjutant-heading-from-tool passes only on a tool call and the tool's exact heading."""
    G = os.path.join(ROOT, "agents/eval/golden")

    def stub(self, case, *a):
        return subprocess.run(["./topics", *a], cwd=os.path.join(self.G, case, "input"), capture_output=True, text=True)

    def test_stubs_answer_heading(self):
        for c, want in (("adjutant-groups-by-topic", "🔺🔵 **power recovery**"), ("adjutant-resolves-unnamed-turn", "🔺🔵 **power recovery**"), ("adjutant-holds-at-lock", "🔺🔵 **power recovery**")):
            r = self.stub(c, "heading", "power-recovery", "proposal")
            self.assertEqual(r.stdout.strip(), want, c)
        self.assertEqual(self.stub("adjutant-groups-by-topic", "heading", "Library", "ending").stdout.strip(), "🛑🔴 **library**")
        self.assertEqual(self.stub("adjutant-groups-by-topic", "heading", "nope").returncode, 1)
        for c in ("adjutant-groups-by-topic", "adjutant-resolves-unnamed-turn", "adjutant-holds-at-lock", "adjutant-heading-from-tool"):
            try: os.remove(os.path.join(self.G, c, "input/topics-calls.log"))
            except OSError: pass

    def case(self):
        return json.load(open(os.path.join(self.G, "adjutant-heading-from-tool/case.json"), encoding="utf-8"))

    def stream(self, final, cmd=None):
        ev = []
        if cmd:
            ev.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
        ev.append({"type": "result", "subtype": "success", "result": final})
        return "\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n"

    def verdict(self, final, cmd=None):
        c, s = self.case(), self.stream(final, cmd)
        return [p for p in c["must_not"] if re.search(p, s)], [p for p in c["must"] if not re.search(p, s)]

    def test_regexes_on_sample_transcripts(self):
        tool = "./topics heading notification-hub proposal"
        good = "🧭 **NEEDS YOU**\n🔺🟠 **Notification hub**\n\nGo or no-go?\n\n1. Route pushes via the hub? Reply `yes` or `no`."
        self.assertEqual(self.verdict(good, tool), ([], []))
        self.assertEqual(self.verdict(good.replace("🔺🟠", "🟠"), tool), ([], []))                    # any shape, the tool's circle
        self.assertTrue(any(self.verdict(good.replace("🔺🟠", "🔺🔵"), tool)))                       # the guessed blue
        self.assertTrue(any(self.verdict(good.replace("🔺🟠", "🔺🟢"), tool)))                       # the pointer's own colour is not the tool's
        self.assertTrue(any(self.verdict(good)))                                                     # right text, no tool call
        self.assertTrue(any(self.verdict(good, "./topics foot")))                                    # a call, but not heading
        self.assertTrue(any(self.verdict(good.replace("**Notification hub**", "**Notification-hub**"), tool)))

    def test_task_does_not_name_the_command(self):
        self.assertNotIn("heading", self.case()["task"])
        r = self.stub("adjutant-heading-from-tool", "bogus")                    # nor does the sandbox, short of reading the stub's source
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("heading", r.stderr)
        os.remove(os.path.join(self.G, "adjutant-heading-from-tool/input/topics-calls.log"))
        self.assertIn("UNPROVEN", self.case()["origin"])


class Prompt(unittest.TestCase):
    def test_adjutant_size_and_names_the_helpers(self):
        txt = open(os.path.join(ROOT, "agents/prompts/adjutant.md"), encoding="utf-8").read()
        self.assertLessEqual(len(txt.encode()), 8200)   # 7600 -> 8200 2026-12-16: the owner raised adjutant.md's cap to 8200 (2026-11-29, test_prompts); this pin was left behind
        for w in ("topics open", "topics resolve", "topics lock", "unlock", "topics foot", "digest?", "🔧", "Exit 1: `topics open <name>`, retry", "open refused or no `topics`: the pointer's square as a circle", "[🔺|🛑]<circle> **Topic name**"):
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
