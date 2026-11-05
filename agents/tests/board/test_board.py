"""Unit tests for agents/bin/board.   python3 -m unittest discover -s agents/tests/board -v"""
import importlib.machinery, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_EMPTY_CLAUDE = tempfile.mkdtemp(prefix="board-claude-")          # no test may read the real ~/.claude (Agents view)
os.environ["BOARD_CLAUDE_HOME"] = _EMPTY_CLAUDE
os.environ["BOARD_AGENTS_CACHE"] = os.path.join(_EMPTY_CLAUDE, "idx.json")
BOARD = os.path.normpath(os.path.join(HERE, "../../bin/board"))
FIXTURE = os.path.join(HERE, "overlord.fixture.md")
ACT_FIXTURE = os.path.join(HERE, "activity.fixture.tsv")
loader = importlib.machinery.SourceFileLoader("board", BOARD)
board = importlib.util.module_from_spec(importlib.util.spec_from_loader("board", loader))
loader.exec_module(board)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="board-test-")
        self.repo = os.path.join(self.tmp, "repo")
        st = os.path.join(self.repo, "agents/state")
        for d in ("runs", "reports", "briefs"):
            os.makedirs(os.path.join(st, d))
        shutil.copy(FIXTURE, os.path.join(st, "overlord.md"))
        open(os.path.join(st, "costs.tsv"), "w").write("ts\tid\tmodel\tturns\tcost_usd\tduration_s\tsubtype\torigin\n"
                                                         "2026-09-30T10:00:00-05:00\t40-podcast-app\tsonnet\t5\t1.50\t9\tsuccess\tattended\n"
                                                         "2026-09-30T11:00:00-05:00\t40-podcast-app\tsonnet\t5\t0.25\t9\tsuccess\tattended\n")
        self.st, self.out = st, os.path.join(self.tmp, "out")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def state(self, text=None):
        p = os.path.join(self.st, "overlord.md")
        if text is not None:
            open(p, "w").write(text)
        return open(p).read()

    def run_board(self, *extra):
        r = subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--out", self.out, "--now", "2026-10-01T09:00:00"] + list(extra),
                           capture_output=True, text=True)
        page = open(os.path.join(self.out, "index.html")).read() if os.path.exists(os.path.join(self.out, "index.html")) else ""
        model = json.load(open(os.path.join(self.out, "board.json"))) if os.path.exists(os.path.join(self.out, "board.json")) else None
        return r, page, model


class Parse(Base):
    def test_fixture_clean_and_card_counts(self):
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        errs = []
        parsed = board.parse_state(self.state(), errs)
        self.assertEqual(errs, [])
        want = len(parsed["tables"]["Open initiatives"]) + len(parsed["tables"]["Ask the owner"]) + len(parsed["watching"]) + len(parsed["tables"]["Recently closed"])
        self.assertGreaterEqual(want, 20)
        # History duplicates every "Recently closed" row (no archive/reports/spec-log dirs in the bare fixture)
        want_total = want + len(parsed["tables"]["Recently closed"])
        self.assertEqual(len(re.findall(r'class="card(?! tri)', page)), want_total)
        self.assertNotIn('class="banner"', page)

    def test_cost_sum_and_age(self):
        _, _, m = self.run_board()
        c = next(c for c in m["cards"] if c["id"] == "40-podcast-app")
        self.assertAlmostEqual(c["cost"], 1.75)
        self.assertEqual(c["age"], 0)  # dispatched 2026-09-30 21:22, now 10-01 09:00 → 0 full days

    def test_broken_row_partial_render(self):
        txt = self.state()
        lines = txt.split("\n")
        i = next(n for n, l in enumerate(lines) if l.startswith("| 22 |"))
        lines[i] = lines[i] + " extra |"
        self.state("\n".join(lines))
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertIn('class="banner"', page)
        self.assertIn("Ask the owner", page)
        self.assertIn("line %d" % (i + 1), page)
        self.assertTrue(any(c["col"] == "closed" for c in m["cards"]))  # the other sections still rendered
        self.assertTrue(any(c["col"] == "waiting" for c in m["cards"]))  # the other ask rows still rendered
        self.assertFalse(any(c["id"] == "#22" for c in m["cards"]))

    def test_header_change_is_visible(self):
        self.state(self.state().replace("| # | asked | initiative | what | staged where | answer |", "| # | asked | initiative | what | answer |"))
        r, page, _ = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertIn("header columns changed", page)

    def test_missing_section_and_last_wake(self):
        self.state(re.sub(r"^## Watching.*?(?=^## )", "", self.state(), flags=re.S | re.M).replace("Last wake:", "Woke:"))
        r, page, _ = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertIn("section heading missing", page)
        self.assertIn("Last wake", page)

    def test_escaped_pipe_in_cell(self):
        errs = []
        t = "## Recently closed\n\n| id | closed | outcome | report |\n|---|---|---|---|\n| x | 2026-09-30 | a \\| b | r |\n"
        rows = board.parse_table("Recently closed", board.EXPECTED["Recently closed"], [(i + 1, l) for i, l in enumerate(t.split("\n")[2:])], 1, errs)
        self.assertEqual(errs, [])
        self.assertEqual(rows[0]["outcome"], "a | b")


class Columns(Base):
    def test_watching_staged_heuristic(self):
        _, _, m = self.run_board()
        by = {c["title"]: c["col"] for c in m["cards"] if c["id"].startswith("w")}
        self.assertEqual(by.get("40-subscription-site-audio apply gate"), "staged")
        self.assertEqual(by.get("50-readeck"), "watching")

    def test_live_pid_means_running(self):
        pid = os.getpid()
        runs = os.path.join(self.st, "runs")
        open(os.path.join(runs, "40-podcast-app.pid"), "w").write(str(pid))
        json.dump({"started": "x", "max_turns": 9, "max_budget_usd": 2}, open(os.path.join(runs, "40-podcast-app.json"), "w"))
        _, _, m = self.run_board()
        self.assertEqual(next(c for c in m["cards"] if c["id"] == "40-podcast-app")["col"], "running")
        json.dump({"finished": "y"}, open(os.path.join(runs, "40-podcast-app.json"), "w"))  # finished run with a leftover pid file
        _, _, m = self.run_board()
        self.assertEqual(next(c for c in m["cards"] if c["id"] == "40-podcast-app")["col"], "open")


class Publish(Base):
    def test_h3_withholds_and_never_copies(self):
        # shape assembled at runtime so this test file itself is not secret-shaped
        secret = "sk-ant-" + "A1b2C3d4E5f6G7h8"
        open(os.path.join(self.st, "reports/70-pod-sweep-1.md"), "w").write("report body " + secret + "\n")
        open(os.path.join(self.st, "reports/20-outage-detection-1.md"), "w").write("clean report\n")
        shutil.copy(os.path.join(HERE, "../../hooks/git/pre-commit"), os.path.join(self.tmp, "x"))  # H3 pattern source exists
        self.state(self.state().replace("`reports/70-pod-sweep-20260930-2128.md`", "`reports/70-pod-sweep-1.md`").replace("`reports/20-outage-detection-20260930-1204.md`", "`reports/20-outage-detection-1.md`"))
        _, page, m = self.run_board()
        self.assertIn("withheld (H3 pattern)", page)
        self.assertFalse(os.path.exists(os.path.join(self.out, "files/reports/70-pod-sweep-1.md")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "files/reports/20-outage-detection-1.md")))
        self.assertNotIn(secret, open(os.path.join(self.out, "index.html")).read() + open(os.path.join(self.out, "board.json")).read())

    def test_whole_page_gate_and_symlink(self):
        secret = "sk-ant-" + "Zz9Yy8Xx7Ww6Vv5U"
        self.state(self.state().replace("Last wake: ", "Last wake: " + secret + " ", 1))
        _, page, m = self.run_board()
        self.assertNotIn(secret, page + json.dumps(m))
        self.assertIn("page withheld", page)
        self.state(self.state().replace(secret + " ", ""))
        os.symlink("/etc/hostname", os.path.join(self.st, "reports/70-pod-sweep-ln.md"))
        self.state(self.state().replace("`reports/70-pod-sweep-20260930-2128.md`", "`reports/70-pod-sweep-ln.md`"))
        self.run_board()
        self.assertFalse(os.path.exists(os.path.join(self.out, "files/reports/70-pod-sweep-ln.md")))

    def test_only_briefs_and_reports_published(self):
        open(os.path.join(self.st, "runs/x.json"), "w").write('{"log":"/secret/path"}')
        self.run_board()
        for root, _, fs in os.walk(os.path.join(self.out, "files")):
            for f in fs:
                self.assertIn(os.path.basename(root), ("briefs", "reports"))
        self.assertFalse(os.path.exists(os.path.join(self.out, "runs")))

    def test_prune_and_marker_guard(self):
        self.run_board()
        stray = os.path.join(self.out, "files/reports/stale.md")
        open(stray, "w").write("old")
        open(os.path.join(self.out, "junk.html"), "w").write("old")
        self.run_board()
        self.assertFalse(os.path.exists(stray))
        self.assertFalse(os.path.exists(os.path.join(self.out, "junk.html")))
        other = os.path.join(self.tmp, "home")
        os.makedirs(other)
        open(os.path.join(other, "precious.txt"), "w").write("keep")
        r = subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--out", other], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(other, "precious.txt")))


class History(Base):
    def by_id(self, m, id_, spec_prefix=None):
        cs = [c for c in m["cards"] if c["col"] == "history" and c["id"] == id_ and (spec_prefix is None or (c.get("spec") or "").startswith(spec_prefix))]
        return cs[0] if cs else None

    def test_closed_rows_duplicated_into_history(self):
        _, _, m = self.run_board()
        closed_ids = {c["id"] for c in m["cards"] if c["col"] == "closed"}
        hist_ids = {c["id"] for c in m["cards"] if c["col"] == "history" and (c.get("spec") or "").startswith("overlord.md")}
        self.assertEqual(closed_ids, hist_ids)
        self.assertTrue(hist_ids)

    def test_archive_table_rows(self):
        os.makedirs(os.path.join(self.repo, "agents/state/archive"))
        open(os.path.join(self.repo, "agents/state/archive/initiatives-test.md"), "w").write(
            "# archive\n\n## Open initiatives (verbatim)\n\n"
            "| id | spec | brief | model | dispatched | status | report |\n|---|---|---|---|---|---|---|\n"
            "| 99-gone | 99 | `briefs/99-gone.md` | sonnet | 2026-08-01 10:00 | DONE and archived | pending |\n\n"
            "## Recently closed (verbatim)\n\n"
            "| id | closed | outcome | report |\n|---|---|---|---|\n"
            "| 98-also-gone | 2026-08-02 | Superseded | pending |\n")
        _, _, m = self.run_board()
        c1 = self.by_id(m, "99-gone", "archive/")
        self.assertIsNotNone(c1)
        self.assertEqual(c1["status"], "DONE and archived")
        self.assertEqual(c1["touched"], "2026-08-01")
        c2 = self.by_id(m, "98-also-gone", "archive/")
        self.assertIsNotNone(c2)
        self.assertEqual(c2["status"], "Superseded")
        self.assertEqual(c2["touched"], "2026-08-02")

    def test_every_report_file_becomes_a_history_card(self):
        open(os.path.join(self.st, "reports/40-podcast-app-20260101-0000.md"), "w").write("clean report body\n")
        _, _, m = self.run_board()
        c = self.by_id(m, "40-podcast-app", "reports/")
        self.assertIsNotNone(c)
        self.assertEqual(c["touched"], "2026-01-01")
        self.assertEqual(c["links"], [{"label": "report", "href": "files/reports/40-podcast-app-20260101-0000.md"}])
        self.assertTrue(os.path.exists(os.path.join(self.out, "files/reports/40-podcast-app-20260101-0000.md")))

    def test_spec_log_entries_parsed(self):
        specs = os.path.join(self.repo, "roadmap/specs")
        os.makedirs(specs)
        open(os.path.join(specs, "90-test.md"), "w").write(
            "# spec 90\n\n## Status\nsomething\n\n## Log\n"
            "- 2026-05-01 (worker) — **First entry.** Body text here\n  continuation line, still part of entry 1.\n\n"
            "- 2026-05-02 — **Second entry.** More body.\n\n## Decision log\nunrelated\n")
        _, _, m = self.run_board()
        e1 = next(c for c in m["cards"] if c["col"] == "history" and c["id"] == "log:90-test:0")
        self.assertEqual(e1["title"], "First entry.")
        self.assertEqual(e1["touched"], "2026-05-01")
        self.assertIn("continuation line", e1["status"])
        e2 = next(c for c in m["cards"] if c["col"] == "history" and c["id"] == "log:90-test:1")
        self.assertEqual(e2["title"], "Second entry.")
        self.assertEqual(e2["touched"], "2026-05-02")
        # the "Decision log" section must not leak in as more Log bullets
        self.assertFalse(any(c["col"] == "history" and c["id"] == "log:90-test:2" for c in m["cards"]))

    def test_history_sorted_newest_first_and_capped_in_html(self):
        errs = []
        parsed = board.parse_state(self.state(), errs)
        base_total = sum(len(parsed["tables"][k]) for k in ("Open initiatives", "Ask the owner", "Recently closed")) + len(parsed["watching"])
        reports = os.path.join(self.st, "reports")
        for i in range(board.HISTORY_LIMIT + 10):
            open(os.path.join(reports, "9-filler-%03d-202601%02d-0000.md" % (i, i % 28 + 1)), "w").write("x\n")
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        hist = [c for c in m["cards"] if c["col"] == "history"]
        self.assertGreater(len(hist), board.HISTORY_LIMIT)
        days = [c["touched_days"] for c in hist if c.get("touched_days") is not None]
        self.assertEqual(days, sorted(days))
        self.assertIn("more — full history in board.json", page)
        self.assertEqual(len(re.findall(r'<div class="card(?! tri)', page)), base_total + board.HISTORY_LIMIT)


class Autonomous(Base):
    def acts(self, m):
        return [c for c in m["cards"] if c["col"] == "autonomous" and c["kind"] == "act"]

    def test_fixture_renders_column_newest_first_within_24h(self):
        shutil.copy(ACT_FIXTURE, os.path.join(self.st, "activity.tsv"))
        open(os.path.join(self.st, "reports/70-pod-sweep-1.md"), "w").write("clean report\n")
        os.makedirs(os.path.join(self.st, "runs"), exist_ok=True)
        json.dump({"finished": "2026-10-01T08:45:00-05:00", "mode": "pulse", "result": {"subtype": "success"}}, open(os.path.join(self.st, "runs/tick.json"), "w"))
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(re.findall(r'class="col c-autonomous"', page)), 1)
        a = self.acts(m)
        self.assertEqual([c["initiative"] for c in a], ["40-podcast-app", "20-outage-detection"])  # the 09-29 row is outside 24 h
        self.assertEqual(a[0]["links"], [{"label": "proof", "href": "files/reports/70-pod-sweep-1.md"}])
        self.assertTrue(os.path.exists(os.path.join(self.out, "files/reports/70-pod-sweep-1.md")))
        self.assertEqual(a[1]["links"], [])  # a command proof stays text
        self.assertIn("proof: <code>kubectl get deploy probe</code>", page)
        self.assertIn("scaled &lt;b&gt;probe&lt;/b&gt; to 0", page)  # escaped, never markup
        self.assertIn("last tick <b>2026-10-01 08:45 · pulse · success</b>", page)

    def test_no_tick_and_empty_file(self):
        open(os.path.join(self.st, "activity.tsv"), "w").write("")
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.acts(m), [])
        self.assertIn("no tick yet", page)
        self.assertIn('class="col c-autonomous"', page)

    def test_malformed_line_partial_render_and_banner(self):
        shutil.copy(ACT_FIXTURE, os.path.join(self.st, "activity.tsv"))
        with open(os.path.join(self.st, "activity.tsv"), "a") as f:
            f.write("not-a-date\ttick\tx\tbroken\t\t\ntoo\tfew\n")
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertIn('class="banner"', page)
        self.assertIn("activity.tsv", page)
        self.assertEqual(len(self.acts(m)), 2)  # the good rows still render
        self.assertTrue(any(c["col"] == "waiting" for c in m["cards"]))

    def test_cap_at_40(self):
        with open(os.path.join(self.st, "activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n")
            for i in range(55):
                f.write("2026-10-01T08:%02d:00-05:00\ttick\tx\tact %d\t\t\n" % (i, i))
        _, _, m = self.run_board()
        self.assertEqual(len(self.acts(m)), board.ACTIVITY_LIMIT)
        self.assertEqual(self.acts(m)[0]["status"], "act 54")

    def test_h3_withholds_secretish_activity_text_and_proof(self):
        secret = "sk-ant-" + "A1b2C3d4E5f6G7h8"
        with open(os.path.join(self.st, "activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n")
            f.write("2026-10-01T08:00:00-05:00\ttick\tx\tused %s\tundo %s\t%s\n" % (secret, secret, secret))
            f.write("2026-10-01T08:01:00-05:00\ttick\tx\tlinks a leaky report\t\treports/leaky.md\n")
        open(os.path.join(self.st, "reports/leaky.md"), "w").write("body " + secret + "\n")
        _, page, m = self.run_board()
        blob = page + json.dumps(m) + "".join(open(os.path.join(r, f)).read() for r, _, fs in os.walk(self.out) for f in fs)
        self.assertNotIn(secret, blob)
        self.assertNotIn("page withheld", page)  # per-field withholding, the page itself survives
        a = self.acts(m)
        self.assertEqual(a[0]["links"], [{"label": "proof", "href": None}])  # the leaky report: no link
        self.assertEqual(a[1]["status"], board.WITHHELD)
        self.assertEqual(a[1]["proof"], board.WITHHELD)

    def test_morning_brief_card_14_lines_and_link(self):
        os.makedirs(os.path.join(self.st, "brief"))
        open(os.path.join(self.st, "brief/2026-09-30-morning.md"), "w").write("old\n")
        open(os.path.join(self.st, "brief/2026-10-01-morning.md"), "w").write("".join("line %d\n" % i for i in range(1, 30)))
        _, page, m = self.run_board()
        b = [c for c in m["cards"] if c["col"] == "autonomous" and c["kind"] == "brief"]
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0]["excerpt"].split("\n")[-1], "line 14")
        self.assertEqual(b[0]["links"], [{"label": "full brief", "href": "files/briefs/2026-10-01-morning.md"}])
        self.assertTrue(os.path.exists(os.path.join(self.out, "files/briefs/2026-10-01-morning.md")))
        self.assertLess(page.index('class="card brief"'), page.index("c-closed"))

    def test_brief_symlink_and_fifo_refused(self):
        os.makedirs(os.path.join(self.st, "brief"))
        target = os.path.join(self.tmp, "target.txt")
        open(target, "w").write("SYMLINK-TARGET-MARKER\n")
        os.symlink(target, os.path.join(self.st, "brief/2026-10-01-morning.md"))
        _, page, m = self.run_board()
        self.assertFalse([c for c in m["cards"] if c.get("kind") == "brief"])
        self.assertNotIn("SYMLINK-TARGET-MARKER", page + json.dumps(m))
        os.unlink(os.path.join(self.st, "brief/2026-10-01-morning.md"))
        os.mkfifo(os.path.join(self.st, "brief/2026-10-02-morning.md"))
        r, _, m = self.run_board()  # must return, not hang
        self.assertFalse([c for c in m["cards"] if c.get("kind") == "brief"])

    def test_proof_shapes_never_link_and_text_is_escaped(self):
        proofs = ["../x.md", "/etc/passwd", "javascript:alert(1)", "https://evil.example/x", "reports/x.md\\n", "reports/../../x.md"]
        with open(os.path.join(self.st, "activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n")
            for i, pr in enumerate(proofs):
                f.write('2026-10-01T08:0%d:00-05:00\ttick\tx\t<script>"q"</script>\t"><img src=x>\t%s\n' % (i, pr))
        _, page, m = self.run_board()
        for c in self.acts(m):
            self.assertEqual(c["links"], [], c["proof"])
        self.assertNotIn("<script>\"q\"", page)
        self.assertNotIn("<img src=x>", page)
        self.assertNotIn('href="javascript', page)

    def test_malformed_ts_text_not_echoed_into_errors(self):
        secret = "sk-ant-" + "A1b2C3d4E5f6G7h8"
        with open(os.path.join(self.st, "activity.tsv"), "w") as f:
            f.write("ts\twho\tinitiative\twhat\tundo\tproof\n%s\ttick\tx\tw\t\t\n" % secret)
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(secret, page + json.dumps(m))
        self.assertNotIn("page withheld", page)

    def test_band_four_lines_exit_zero(self):
        shutil.copy(ACT_FIXTURE, os.path.join(self.st, "activity.tsv"))
        open(os.path.join(self.st, "next.md"), "w").write("now · finish the board\non deck · mods\n")
        r = subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--band", "--now", "2026-10-01T09:00:00"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0], "now · finish the board")
        self.assertRegex(lines[1], r"^asks · \d+ waiting on you · \d+ in flight · \d+ idle ≥3d(?: · oldest #\d+ \d+d.*)?$")
        self.assertEqual(lines[2], "ran · 2")
        self.assertEqual(lines[3], "tick · none")
        open(os.path.join(self.st, "next.md"), "w").write("now · a\x1b[31mred\x07\n")
        r = subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--band"], capture_output=True, text=True)
        self.assertNotIn("\x1b", r.stdout)
        r = subprocess.run([sys.executable, BOARD, "--repo", "/nonexistent", "--band"], capture_output=True, text=True)
        self.assertEqual((r.returncode, len(r.stdout.splitlines())), (0, 4))


PRI = ("re-ranked 2026-10-01 08:00 CT\n\n| # | slot | what | why | next (who) | since | source |\n|---|---|---|---|---|---|---|\n"
       "| 1 | tap | Delete stale pods | G1 no pod stuck >24 h | reply delete (framework) | 09-30 | morning brief |\n"
       "| 2 | tap | Second tap row | G1 x | tap it (the owner) | 09-30 | thread |\n"
       "| 3 | reply | Answer ask 22 | G1 unblocks things | reply go (the owner) | 09-29 | ask #22 |\n"
       "| 4 | at-pc | Sonarr mapping | G1 imports | set it (the owner) | 09-28 | ask #22 |\n")
THR = ("updated 2026-10-01 08:00 CT\n\n| thread | waiting on | since | how to check | tag |\n|---|---|---|---|---|\n"
       "| Vendor page | the maker | 09-20 | `grep x y` | vendor |\n| Jellyfin fault | the owner | 09-30 | `grep backup z` | house |\n")
ARC = ("updated 2026-10-01 08:00 CT\n\n## Specs\n| spec | status | owner | initiatives | last moved | alarms |\n|---|---|---|---|---|---|\n"
       "| 20 | Status line in full here | framework | 20-door | 2026-09-30 | STALE |\n| 30 | quiet | the owner | — | 2026-08-01 | DEAD ORPHAN |\n\n"
       "## Outside the phases\n| spec | status | owner | initiatives | last moved | alarms |\n|---|---|---|---|---|---|\n| paint-picker | live | the owner | — | 2026-09-04 | — |\n\n"
       "## Chains\n- A → B · why\n\n## Moved since 2026-09-30\n- one thing moved\n\n## Alarms\n- none\n")
NXT = "updated 2026-10-01 08:00 CT\n- now · fix the thing\n- on deck · then this\n- week · unset\n"
WKL = "# Weekly hour — 2026-09-27\n**Last week**\n- a thing\n## Still want this?\n1. close x\n## Decided\n"


class Review(Base):
    """board.json `review` and `alarms` (80-adjutant-mod): counts and dates for the overmind board and the deny warning."""
    def put(self, rel, data, mode="w"):
        f = os.path.join(self.st, rel)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        open(f, mode).write(data)
        return f

    def test_absent_files_give_empty_not_a_crash(self):
        r, _, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(m["review"]), ["debriefs_since", "drift_since", "gates", "golden", "last_marker"])
        self.assertIsNone(m["review"]["last_marker"])
        self.assertIsNone(m["review"]["gates"])
        self.assertIsNone(m["review"]["golden"])
        self.assertEqual(m["alarms"], {"recent_denies": 0, "stale_guard": []})

    def test_review_counts_since_last_marker_and_recent_denies(self):
        self.put("notes-to-overmind.md", "<!-- overmind review 2026-09-20 (old) -->\n<!-- overmind review 2026-09-28 (new) -->\n")
        self.put("drift.log",
                 "2026-09-25T10:00:00-05:00 | hook-block:H4 | x | interactive: before the marker\n"
                 "2026-09-29T10:00:00-05:00 | hook-block:H4 | x | overseer: a\n"
                 "2026-09-29T10:01:00-05:00 | hook-ask:H4 | x | interactive/worker: b\n"
                 "2026-09-29T10:02:00-05:00 | classifier-deny | x | y\n"
                 "2026-09-29T10:03:00-05:00 | waived-F | x | y\n"
                 "2026-09-29T10:04:00-05:00 | gate-waived | x | y\n"
                 "2026-10-01T08:50:00-05:00 | hook-block:H1 | x | interactive: ten minutes ago\n"
                 "2026-10-01T08:30:00-05:00 | hook-block:H1 | x | interactive: thirty minutes ago\n"
                 "2026-10-01T08:55:00-05:00 | hook-block:H1 | x | overseer: not the adjutant\n"
                 "not a drift line\n")
        self.put("drift.log.bad", "")
        with open(os.path.join(self.st, "drift.log"), "ab") as fh:
            fh.write(b"2026-10-01T08:56:00-05:00 | note | - | bad byte \xff\xfe here\n")
        self.put("debriefs/a.md", "x")
        self.put("evals/gates.last", "230/230 gate cases match\n")
        self.put("evals/golden/20261001-0800.json", json.dumps({"ran": "2026-10-01T08:00:00-05:00", "results": [{"caught": True}, {"caught": True}, {"caught": False}]}))
        self.put("evals/golden/20260930-0800.json", json.dumps({"ran": "2026-09-30T08:00:00-05:00", "results": [{"caught": False}]}))
        r, _, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        rv = m["review"]
        self.assertEqual(rv["last_marker"], "2026-09-28")
        self.assertEqual(rv["drift_since"], {"hook-ask": 1, "hook-block": 4, "classifier-deny": 1, "waived": 2})
        self.assertEqual(rv["debriefs_since"], 1)
        self.assertEqual(rv["gates"], "230/230 gate cases match")
        self.assertEqual(rv["golden"], {"caught": 2, "total": 3, "ts": "2026-10-01T08:00:00-05:00"})
        self.assertEqual(m["alarms"]["recent_denies"], 1)    # only the interactive one inside 15 min

    def test_malformed_golden_and_secretish_gates_line(self):
        self.put("evals/golden/20261001-0800.json", "{not json")
        self.put("evals/gates.last", "sk-ant-api03-" + "A1b2C3d4" * 6 + "\n")
        r, _, m = self.run_board()
        self.assertIsNone(m["review"]["golden"])
        self.assertNotIn("sk-ant", json.dumps(m))


class StaleGuard(Base):
    """The stale-guard alarm: installed guard files compared with the repo copies by content (never via `install --check`)."""
    NAMES = ["role-guard.py", "role-guard-wrapper.sh", "guard-bash.sh", "handoff.py"]
    SRC = {"role-guard.py": "agents/hooks/", "role-guard-wrapper.sh": "agents/hooks/", "guard-bash.sh": "agents/hooks/", "handoff.py": "agents/lib/"}

    def setUp(self):
        super().setUp()
        self.hooks = os.path.join(self.tmp, "hooks")
        os.makedirs(self.hooks)
        for n in self.NAMES:
            os.makedirs(os.path.join(self.repo, self.SRC[n]), exist_ok=True)
            for d in (os.path.join(self.repo, self.SRC[n]), self.hooks):
                open(os.path.join(d, n), "w").write("same " + n)

    def test_match_is_quiet(self):
        self.assertEqual(board.stale_guard(self.repo, self.hooks), [])

    def test_differ_is_named(self):
        open(os.path.join(self.hooks, "role-guard.py"), "w").write("older")
        self.assertEqual(board.stale_guard(self.repo, self.hooks), ["role-guard.py"])

    def test_missing_installed_file_is_stale(self):
        os.remove(os.path.join(self.hooks, "handoff.py"))
        self.assertEqual(board.stale_guard(self.repo, self.hooks), ["handoff.py"])
        self.assertEqual(board.stale_guard(self.repo, os.path.join(self.tmp, "no-such-dir")), self.NAMES)

    def test_unreadable_installed_file_is_stale_and_never_raises(self):
        os.remove(os.path.join(self.hooks, "guard-bash.sh"))
        os.mkdir(os.path.join(self.hooks, "guard-bash.sh"))      # open() fails with IsADirectoryError
        self.assertEqual(board.stale_guard(self.repo, self.hooks), ["guard-bash.sh"])

    def test_render_carries_it_and_survives(self):
        open(os.path.join(self.hooks, "role-guard.py"), "w").write("older")
        old = os.environ.get("BOARD_HOOKS_DIR")
        os.environ["BOARD_HOOKS_DIR"] = self.hooks
        try:
            r = subprocess.run([sys.executable, BOARD, "--repo", self.repo, "--out", self.out, "--now", "2026-10-01T09:00:00"], capture_output=True, text=True)
        finally:
            if old is None:
                del os.environ["BOARD_HOOKS_DIR"]
            else:
                os.environ["BOARD_HOOKS_DIR"] = old
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.load(open(os.path.join(self.out, "board.json")))
        self.assertEqual(m["alarms"]["stale_guard"], ["role-guard.py"])
        self.assertIn("installed guard differs from the repo", open(BOARD).read())    # the web renderer's row (JS, no node here)


class Strategist(Base):
    def put(self, name, text, sub=""):
        d = os.path.join(self.st, sub) if sub else self.st
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, name), "w").write(text)

    def seed(self, weekly=WKL):
        self.put("priorities.md", PRI); self.put("threads.md", THR); self.put("arc.md", ARC); self.put("next.md", NXT)
        if weekly is not None:
            self.put("2026-09-27-weekly.md", weekly, "brief")

    def test_panes_render_from_the_four_files_and_the_weekly_card(self):
        self.seed()
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        for h in ("Your three", "Weekly hour", "Arc", "Threads"):
            self.assertIn(h + " <span", page)
        sg = m["strategist"]
        self.assertEqual([x["slot"] for x in sg["priorities"]], ["tap", "tap", "reply", "at-pc"])
        self.assertEqual(len(sg["arc"]), 2); self.assertEqual(len(sg["outside"]), 1); self.assertEqual(len(sg["threads"]), 2)
        self.assertIn("fix the thing", page)
        self.assertIn("(next.md 1h ago)", page)
        self.assertEqual(sg["weekly"]["decided"], False)
        self.assertIn("reply to decide", page)
        self.assertTrue(os.path.exists(os.path.join(self.out, "files/briefs/2026-09-27-weekly.md")))

    def test_next_md_hold_bullet_and_nobody_rows_are_tolerated(self):
        # 80-strategist-active: next.md gains an optional 4th `- hold · …` bullet and priorities.md a `(nobody)` who; the board must render both without an error banner
        self.seed()
        self.put("next.md", NXT + "- hold · stop re-asking the restore drill\n")
        self.put("priorities.md", PRI.replace("(the owner)", "(nobody)", 1))
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(m["strategist"]["next"]["now"], "fix the thing")
        self.assertEqual(m["strategist"]["next"]["week"], "unset")
        self.assertEqual(m.get("errors", []), [])
        self.assertEqual(len(m["strategist"]["priorities"]), 4)
        self.assertIn("fix the thing", page)

    def test_your_three_is_top_row_per_slot_rest_collapsed_and_tap_target(self):
        self.seed()
        _, page, _ = self.run_board()
        three = page.split('class="col c-three"')[1].split("</section>")[0]
        self.assertEqual(three.count('class="row"'), 4)  # 3 slots on top + 1 inside <details>
        self.assertIn("all priorities (4)", three)
        self.assertIn('href="#card-_22"', three)  # source '#22' -> the ask card
        self.assertIn('id="card-_22"', page)
        self.assertNotIn("Second tap row", three.split("<details>")[0])

    def test_narrow_order_is_asserted(self):
        self.seed()
        _, page, _ = self.run_board()
        media = page.split("@media(max-width:700px){")[1].split("</style>")[0]
        order = [(int(n), k) for k, n in re.findall(r"\.col\.c-([a-z]+)\{order:(-?\d+)\}", media)]
        self.assertEqual([k for _, k in sorted(order)][:7], ["three", "waiting", "weekly", "autonomous", "arc", "threads", "running"])
        self.assertIn("flex-direction:column", media)

    def test_house_threads_first(self):
        self.seed()
        _, page, _ = self.run_board()
        th = page.split('class="col c-threads"')[1]
        self.assertLess(th.index("Jellyfin fault"), th.index("Vendor page"))

    def test_malformed_priorities_is_skipped_with_banner_exit_2(self):
        self.seed()
        self.put("priorities.md", PRI.replace("| slot |", "| when |"))
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertIn('class="banner"', page)
        self.assertIn("priorities.md", page)
        self.assertEqual(m["strategist"]["priorities"], [])
        self.assertEqual(len(m["strategist"]["threads"]), 2)  # the other files still render

    def test_bad_slot_row_is_skipped_with_banner(self):
        self.seed()
        self.put("priorities.md", PRI.replace("| 3 | reply |", "| 3 | someday |"))
        r, _, m = self.run_board()
        self.assertEqual(r.returncode, 2)
        self.assertEqual(len(m["strategist"]["priorities"]), 3)

    def test_secret_shaped_row_is_withheld(self):
        self.seed()
        tok = "Bearer " + "A1b2C3d4" * 4
        self.put("threads.md", THR.replace("the maker", "x " + tok))
        r, page, m = self.run_board()
        self.assertNotIn(tok, page)
        self.assertNotIn(tok, json.dumps(m))
        self.assertIn(board.WITHHELD, page)

    def test_weekly_card_decided_and_aged_out(self):
        self.seed(weekly=WKL + "yes, all picks (the owner 2026-09-28)\n")
        _, page, m = self.run_board()
        self.assertTrue(m["strategist"]["weekly"]["decided"])
        self.assertIn("c-weekly decided", page)
        os.remove(os.path.join(self.st, "brief/2026-09-27-weekly.md"))
        self.put("2026-09-10-weekly.md", WKL, "brief")
        _, _, m = self.run_board()
        self.assertIsNone(m["strategist"]["weekly"])

    def test_no_strategist_files_is_quiet(self):
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no priorities.md yet", page)
        self.assertEqual(m["strategist"]["priorities"], [])


class Band(Base):
    """/band (80-board-band): the static floating-window page and the serve.py allow-list. No JS runtime on node1,
    so the page is checked structurally (CSP hash, no HTML sinks, guarded reads); serve.py is run for real."""

    def _serve_ns(self):
        yml = open(os.path.join(HERE, "../../../k8s/board/board.yaml")).read()
        m = re.search(r"  serve\.py: \|\n((?:    .*\n|\n)+)", yml)
        src = "\n".join(l[4:] for l in m.group(1).splitlines())
        return src

    def test_band_written_static_and_pinned(self):
        r, page, _ = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        band = open(os.path.join(self.out, "band.html")).read()
        self.assertEqual(band, board.render_band())
        h = __import__("base64").b64encode(__import__("hashlib").sha256(board.BAND_JS.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-%s'" % h, band)
        self.assertIn("default-src 'none'", band)
        self.assertNotRegex(band, r"(?i)(src|href)=[\"']?https?://")  # no external assets, no CDN
        self.assertNotRegex(board.BAND_JS, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function")
        self.assertIn("textContent", board.BAND_JS)
        self.assertIn("prefers-color-scheme:dark", band)
        self.assertFalse(board.secretish(board.load_h3(os.path.join(HERE, "../../..")), board.pg_no_csp(band)))

    def test_band_says_adjutant_and_framework_block(self):
        band = board.render_band()
        self.assertIn("<title>adjutant band</title>", band)
        self.assertIn("ADJUTANT", band)
        self.assertNotIn("OVERLORD", band)
        r, _, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("framework", m)
        self.assertEqual(set(m["framework"]), {"strategist", "coordinator"})   # missing strategist.json / asks/ = None, never a crash
        st = os.path.join(self.repo, "agents/state")
        os.makedirs(os.path.join(st, "asks"), exist_ok=True)
        json.dump({"last_run": "2026-10-01T08:58:00-05:00", "last_ok": "2026-10-01T08:58:00-05:00", "last_rc": 3, "mode": "re<b>concile"}, open(os.path.join(st, "strategist.json"), "w"))
        open(os.path.join(st, "asks/2026-10-01-1-x.md"), "w").write("# q\n")
        open(os.path.join(st, "asks/2026-10-01-2-y.md"), "w").write("# q\n\n## View 2026-10-01T09:00\n- fact\n")
        _, _, m = self.run_board()
        self.assertEqual(m["framework"]["strategist"], {"last_run": "2026-10-01T08:58:00-05:00", "last_ok": "2026-10-01T08:58:00-05:00", "rc": 3, "mode": "rebconcile"})   # markup characters stripped, never rendered
        self.assertEqual((m["framework"]["coordinator"]["pending"], m["framework"]["coordinator"]["asks"]), (1, 2))
        os.symlink("/etc/hostname", os.path.join(st, "asks/2026-10-01-3-link.md"))   # security review: never followed, never counted
        os.mkfifo(os.path.join(st, "asks/2026-10-01-4-fifo.md"))                      # never opened blocking (the render must not hang)
        json.dump({"last_run": "not a time <script>", "last_rc": 0}, open(os.path.join(st, "strategist.json"), "w"))
        _, _, m = self.run_board()
        self.assertEqual((m["framework"]["coordinator"]["pending"], m["framework"]["coordinator"]["asks"]), (1, 2))
        self.assertEqual(m["framework"]["strategist"]["last_run"], "")                 # only an ISO timestamp is published

    def test_inbox_asks_counted_in_coordinator_block(self):
        """review 15: asks addressed to the adjutant/overmind that nobody has claimed or settled are counted, with the oldest one's age."""
        st = os.path.join(self.repo, "agents/state")
        os.makedirs(os.path.join(st, "asks"), exist_ok=True)
        w = lambda n, t: open(os.path.join(st, "asks", n), "w").write(t)
        w("2026-09-25-1-unclaimed.md", "# Finish notice\ntopic: x\nkind: CONCERN for the overmind/adjutant (its session is unreachable)\n\n- fact\n")        # 6 d old, unclaimed
        w("2026-09-29-2-claimed.md", "# f\ntopic: x\nkind: FACTS + DECISION for the Adjutant\n\n- fact\nclaimed: adjutant 2026-09-30T08:00:00-05:00\n")   # taken
        w("2026-09-27-3-settled.md", "# f\ntopic: x\nkind: CONCERN for the overmind\n\n- fact\nsettled: merged 2026-09-28T08:00:00-05:00\n")     # done
        w("2026-09-26-4-view.md", "# q\ntopic: x\nkind: FACTS - read-only\n\n## View 2026-09-26T09:00\n- fact\n")                           # an ask TO the coordinator
        w("2026-09-30-5-unclaimed.md", "# f\ntopic: x\nkind: CONCERN for the overmind\n\n- fact\n")                                           # 1 d old, unclaimed
        w("2026-09-20-6-late-kind.md", "# f\n1\n2\n3\n4\n5\nkind: for the overmind\n")                                                          # kind: past line 6 is not a kind line
        _, _, m = self.run_board()
        co = m["framework"]["coordinator"]
        self.assertEqual((co["inbox_unclaimed"], co["inbox_oldest_days"]), (2, 6))
        self.assertEqual(co["asks"], 6)                                                  # existing numbers untouched
        self.assertIn("inbox: '+b.coord.ibn+' unclaimed (oldest '+b.coord.ibd+' d)", board.BAND_JS)
        w("2026-09-25-1-unclaimed.md", "# f\nkind: CONCERN for the overmind\nclaimed: overmind 2026-10-01T08:00:00-05:00\n")
        _, _, m = self.run_board()
        co = m["framework"]["coordinator"]
        self.assertEqual((co["inbox_unclaimed"], co["inbox_oldest_days"]), (1, 1))

    def test_band_survives_missing_or_malformed_keys(self):
        js = board.BAND_JS
        # distil() guards every nested read with a type check or default; a throw lands in .catch (banner, not blank)
        for guard in ("d=d&&typeof d==='object'?d:{}", "arr(s.priorities)", "Number(d.rendered_epoch)||0", "Array.isArray(v)?v:[]"):
            self.assertIn(guard, js)
        self.assertIn(".catch(function(e){failed=", js)
        self.assertNotRegex(js, r"d\.strategist\.|\bs\.next\.[a-z]+\.")  # no unguarded deep reads
        self.assertTrue(js.count("(") == js.count(")") and js.count("{") == js.count("}") and js.count("[") == js.count("]"))

    def test_serve_allowlist(self):
        import http.client, threading, types
        src = self._serve_ns().replace('http.server.ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()', "")
        ns = {}
        exec(compile(src.replace('ROOT = "/www"', "ROOT = %r" % self.out), "serve.py", "exec"), ns)
        self.run_board()
        os.makedirs(os.path.join(self.out, "files/reports"), exist_ok=True)
        open(os.path.join(self.out, ".board-www"), "a").close()
        srv = ns["http"].server.ThreadingHTTPServer(("127.0.0.1", 0), ns["H"])
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def get(path, method="GET"):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
                c.request(method, path)
                r = c.getresponse()
                return r.status, r.getheader("Content-Type"), r.read()
            st, ct, body = get("/band")
            self.assertEqual(st, 200)
            self.assertIn("text/html", ct)
            self.assertEqual(body.decode(), board.render_band())
            self.assertEqual(get("/band?x=1")[0], 200)
            self.assertEqual(get("/band", "HEAD")[0], 200)
            self.assertEqual(get("/board.json")[0], 200)
            self.assertEqual(get("/")[0], 200)
            for bad in ("/foo", "/band/", "/band.html", "/band.htm", "/bandx", "/band/../board.json", "/.board-www", "/.render.lock", "/files/", "/BAND"):
                self.assertEqual(get(bad)[0], 404, bad)
        finally:
            srv.shutdown()


class PulseSection(Base):
    """agents/state/pulse.md (agents/bin/pulse) shows as a short section; absent file = no section, no error."""
    def test_absent(self):
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNone(m["pulse"])
        self.assertNotIn('class="pulse"', page)

    def test_present(self):
        open(os.path.join(self.st, "pulse.md"), "w").write(
            "# Framework pulse\n\nAs of 2026-10-01 · last 14 days · 5 patterns seen.\n\n## New since the previous pulse\n\n- 2\u00d7 note \u2014 x\n\n"
            "## Keeps coming up (ranked)\n\n**4\u00d7 drift:a**\nfirst thing\nlast 2026-10-01 \u00b7 drift.log\n\n**3\u00d7 note**\nsecond\nlast x\n\n"
            "## Suggested fixes (the overmind's)\n\n- (empty)\n\n## Nudge\n\nNothing newly crossed the threshold.\n\n<!-- pulse-keys\n-->\n")
        r, page, m = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(m["pulse"]["top"], ["4\u00d7 drift:a: first thing", "3\u00d7 note: second"])
        self.assertEqual(m["pulse"]["new"], 1)
        self.assertIn("Framework pulse", page)


class LiveCeiling(Base):
    """board.json ceiling_live + the binding cell (80-board-live-ceiling). A fake `ceiling` stands in for the real one (BOARD_CEILING_EXE)."""
    def fake(self, unatt, live):
        exe = os.path.join(self.tmp, "ceiling-fake")
        body = "#!/bin/sh\n"
        body += 'if [ "$1" = --live ]; then %s; fi\n' % ("exit 1" if live is None else "{ echo '%s'; exit 0; }" % json.dumps(live))
        body += "echo '%s'\n" % json.dumps(unatt)
        open(exe, "w").write(body)
        os.chmod(exe, 0o755)
        return exe

    def render(self, unatt, live, handoffs=()):
        hd = os.path.join(self.st, "handoffs")
        os.makedirs(hd, exist_ok=True)
        for i, (stt, hid) in enumerate(handoffs):
            open(os.path.join(hd, "2026-10-29-%d-x.md" % i), "w").write("---\nid: %s\ntopic: t\nstatus: %s\n---\nbody\n" % (hid, stt))
        os.environ["BOARD_CEILING_EXE"] = self.fake(unatt, live)
        try:
            return self.run_board()
        finally:
            del os.environ["BOARD_CEILING_EXE"]

    U = {"date": "2026-10-29", "usd_used": 1.65, "usd_ceiling": 25, "spent": False, "attended_usd": 3.0}

    def test_live_spent_is_red_with_held_count(self):
        r, page, m = self.render(self.U, {"date": "d", "live_usd": 11.11, "live_cap": 10.0, "spent": True},
                                 [("open", "-"), ("open", "99-never-dispatched"), ("closed", "-"), ("open", "40-podcast-app")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(m["ceiling_live"], {"usd_used": 11.11, "usd_ceiling": 10.0, "spent": True})
        self.assertEqual(m["ceiling_binding"]["which"], "live")
        self.assertEqual(m["held_handoffs"], 2)  # the closed one and the one already on the board do not count
        self.assertRegex(page, r'<span class="pill bad" id="ceiling">live roles <b>\$11.11 of \$10.00</b> SPENT · <b>2</b> handoffs held')

    def test_unattended_spent_binds_when_live_not(self):
        r, page, m = self.render(dict(self.U, usd_used=26, spent=True), {"live_usd": 1, "live_cap": 10.0, "spent": False})
        self.assertEqual(m["ceiling_binding"]["which"], "unattended")
        self.assertIn('class="pill bad" id="ceiling">unattended', page)

    def test_not_spent_not_red_smaller_headroom_binds(self):
        r, page, m = self.render(self.U, {"live_usd": 9.0, "live_cap": 10.0, "spent": False})
        self.assertEqual(m["ceiling_binding"]["which"], "live")  # $1 left vs $23.35
        self.assertIn('class="pill" id="ceiling">live roles', page)
        self.assertNotIn("held", re.search(r'id="ceiling">.*?</span>', page).group(0))

    def test_uncapped_1000_is_not_red(self):
        r, page, m = self.render(self.U, {"live_usd": 42.2, "live_cap": 1000.0, "spent": False})
        self.assertEqual(m["ceiling_binding"]["which"], "unattended")
        self.assertNotIn('class="pill bad" id="ceiling"', page)
        self.assertEqual(m["ceiling_live"]["usd_ceiling"], 1000.0)

    def test_no_live_seats_falls_back_to_unattended(self):
        r, page, m = self.render(self.U, None)
        self.assertIsNone(m["ceiling_live"])
        self.assertEqual(m["ceiling_binding"]["which"], "unattended")
        self.assertIn("unattended <b>$1.65 of $25.00</b>", page)

    def test_oldest_ask_in_model_page_and_band(self):
        r, page, m = self.run_board()
        o = m["oldest_ask"]
        self.assertEqual((o["n"], o["age_days"]), ("18", 7))  # fixture's oldest row, asked 2026-09-24, now 10-01
        self.assertIn("oldest #18 7d", page)
        self.assertIn("oldest #18 7d", "\n".join(board.band(self.repo, board.dt.datetime(2026, 10, 1, 9))))

    def test_oldest_ask_reply_phrase(self):
        rows = [{"#": "5", "asked": "2026-10-20", "what": 'x · reply: "stage them" / "keep"'}, {"#": "9", "asked": "2026-10-25", "what": "y"}]
        o = board.oldest_ask(rows, board.dt.datetime(2026, 10, 29))
        self.assertEqual((o["n"], o["age_days"], o["reply"]), ("5", 9, '"stage them" / "keep"'))
        self.assertIsNone(board.oldest_ask([], board.dt.datetime(2026, 10, 29)))


if __name__ == "__main__":
    unittest.main()
