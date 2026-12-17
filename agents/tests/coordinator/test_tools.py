"""Tests for the 80-coordinator-live tools: dispatch (handoff refusal), topics, handoff, row, finish-notice, ceiling --live, usage plan.
Every test works in temp dirs through AGENTS_REPO / FN_REPO and stub executables; no live state is read or written.
python3 -m unittest discover -s agents/tests/coordinator -p 'test_tools.py' -v"""
import json, os, shutil, stat, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AG = os.path.normpath(os.path.join(HERE, "../.."))
BIN = os.path.join(AG, "bin")
GENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null")
for k in ("AGENT_ROLE", "AGENTS_REPO", "DISPATCH_ROLE", "DISPATCH_HANDOFF_CHECK", "FN_REPO", "FN_AGENTS_JSON"):
    GENV.pop(k, None)


def run(cmd, env=None, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, env=env or GENV, **kw)


def put(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


EXE = stat.S_IRWXU


def slurp(path):
    with open(path) as fh:
        return fh.read()


class Tree(unittest.TestCase):
    """A temp 'repo' with the tools under test copied into agents/bin and stubs for their neighbours."""
    tools = ()

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="tools-")
        os.makedirs(os.path.join(self.d, "agents/bin"))
        for t in self.tools + ("status-lock",):
            shutil.copy(os.path.join(BIN, t), os.path.join(self.d, "agents/bin", t))
        os.makedirs(os.path.join(self.d, "agents/lib"))
        shutil.copy(os.path.join(BIN, "../lib/ledger.sh"), os.path.join(self.d, "agents/lib/ledger.sh"))
        shutil.copy(os.path.join(BIN, "../lib/topics_reg.py"), os.path.join(self.d, "agents/lib/topics_reg.py"))
        self.sess = os.path.join(self.d, "agents/state/sessions")
        os.makedirs(self.sess)
        self.env = dict(GENV, AGENTS_REPO=self.d, STATUS_LOCK_FILE=self.d + ".lock")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)
        if os.path.exists(self.d + ".lock"):
            os.remove(self.d + ".lock")

    def bin(self, name, *a, env=None, **kw):
        return run([os.path.join(self.d, "agents/bin", name), *a], env=env or self.env, **kw)


class Dispatch(Tree):
    tools = ("dispatch",)

    def setUp(self):
        super().setUp()
        put(os.path.join(self.d, "agents/bin/ceiling"), "#!/bin/sh\necho ceiling-stub\n", EXE)
        self.brief = os.path.join(self.d, "brief.md")
        put(self.brief, "# brief\n")
        self.env.update(DISPATCH_DRY="1", DISPATCH_WT_ROOT=os.path.join(self.d, "wt"))
        # role.sh stub: role from STUB_ROLE, sid from STUB_SID
        put(os.path.join(self.d, "agents/lib/role.sh"), '#!/bin/sh\ncase "$1" in role) echo "${STUB_ROLE:-interactive}";; sid) echo "${STUB_SID:-}";; esac\n', EXE)
        put(os.path.join(self.d, "chk.sh"), '#!/bin/sh\n[ "$1" = "%s/open.md" ]\n' % self.d, EXE)
        self.env["DISPATCH_HANDOFF_CHECK"] = os.path.join(self.d, "chk.sh")
        put(os.path.join(self.d, "fld.sh"), '#!/bin/sh\necho "${STUB_HID:-40-thing}"\n', EXE)
        self.env["DISPATCH_HANDOFF_FIELD"] = os.path.join(self.d, "fld.sh")

    def go(self, *extra, role="coordinator"):
        return self.bin("dispatch", "40-thing", self.brief, *extra, env=dict(self.env, STUB_ROLE=role, STUB_SID="cli-sid-1"))

    def ledger(self):
        p = os.path.join(self.d, "agents/state/costs.tsv")
        return [l.split("\t") for l in slurp(p).splitlines()[1:]] if os.path.exists(p) else []

    def test_unattended_dry_run_writes_a_reservation_and_releases_it(self):   # F5: reserve under the flock, release on an exit before launch
        r = self.go("--budget", "7", "--handoff", os.path.join(self.d, "open.md"))
        self.assertEqual(r.returncode, 0, r.stderr)
        key = json.loads(r.stdout)["reservation"]
        self.assertTrue(key.startswith("40-thing@"), key)
        rows = self.ledger()
        self.assertEqual([(c[4], c[6], c[7], c[8]) for c in rows], [("7", "reserved", "unattended", key), ("0", "released", "unattended", key)])

    def test_no_room_for_the_budget_is_exit_3_and_no_reservation(self):
        put(os.path.join(self.d, "agents/bin/ceiling"), '#!/bin/sh\n[ "$1" = --reserve ] && exit 1; echo ceiling-stub\n', EXE)
        r = self.go("--handoff", os.path.join(self.d, "open.md"))
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("no room", r.stderr)
        self.assertEqual(self.ledger(), [])

    def test_a_held_claim_refuses_a_second_dispatch_of_the_id(self):   # F6: flock -n runs/<id>.lock, taken first
        runs = os.path.join(self.d, "agents/state/runs"); os.makedirs(runs, exist_ok=True)
        lk = os.path.join(runs, "40-thing.lock")
        put(lk, "pid 4242 (coordinator) since then\n")
        holder = subprocess.Popen(["flock", "-o", lk, "sleep", "30"])
        try:
            for _ in range(50):
                if subprocess.run(["flock", "-n", lk, "true"]).returncode != 0: break
                subprocess.run(["sleep", "0.05"])
            r = self.go(role="interactive")
        finally:
            holder.kill(); holder.wait()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("being dispatched by another process (pid 4242", r.stderr)
        self.assertEqual(self.go(role="interactive").returncode, 0)   # released → the next one passes

    def test_attended_dispatch_reserves_nothing(self):
        r = self.go(role="interactive")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["reservation"], "")
        self.assertEqual(self.ledger(), [])

    def test_coordinator_without_handoff_is_refused_exit_4_and_nothing_launched(self):
        r = self.go()
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("needs --handoff", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "wt")))
        self.assertFalse(os.path.exists(os.path.join(self.d, "agents/state/runs")))

    def test_coordinator_with_a_closed_or_unknown_handoff_is_refused(self):
        r = self.go("--handoff", os.path.join(self.d, "closed.md"))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("is not open", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "wt")))

    def test_coordinator_with_an_open_handoff_proceeds_and_records_it(self):
        r = self.go("--handoff", os.path.join(self.d, "open.md"))
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j["handoff"], os.path.join(self.d, "open.md"))
        self.assertEqual(j["dispatcher_sid"], "cli-sid-1")
        self.assertEqual(j["role"], "coordinator")
        self.assertEqual(j["origin"], "unattended")   # a live framework role is bound by the daily ceiling

    def test_coordinator_with_another_initiatives_handoff_is_refused(self):   # 2026-10-26 #4
        self.env["STUB_HID"] = "40-other"
        r = self.go("--handoff", os.path.join(self.d, "open.md"))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("authorises its own work only", r.stderr)

    def test_adjutant_needs_no_handoff_and_records_attended(self):
        r = self.go(role="adjutant")
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual((j["handoff"], j["origin"]), ("", "attended"))


class Topics(Tree):
    tools = ("topics",)

    def t(self, *a):
        return self.bin("topics", *a)

    def test_ring_gives_next_free_colour_and_reuses_a_closed_one(self):
        self.assertEqual(self.t("open", "alpha", "40-a").stdout.strip(), "🟦")
        self.assertEqual(self.t("open", "beta").stdout.strip(), "🟥")
        self.assertEqual(self.t("close", "alpha").returncode, 0)
        self.assertEqual(self.t("open", "gamma").stdout.strip(), "🟨")   # a closed topic's colour stays its own (topic-colours.tsv): a new topic takes the next free one
        self.assertEqual(self.t("open", "alpha").stdout.strip(), "🟦")   # ...and the closed topic gets it back on reopen
        self.assertEqual(self.t("open", "beta", "50-b").stdout.strip(), "🟥")   # re-open = same square, ids merged
        self.assertIn("50-b", self.t("list").stdout)

    def test_fourth_topic_refused_unless_forced_seventh_never(self):
        for n in ("a", "b", "c"):
            self.assertEqual(self.t("open", n).returncode, 0)
        r = self.t("open", "d")
        self.assertEqual(r.returncode, 1)
        self.assertIn("park one first", r.stderr)
        for n in ("d", "e", "f"):
            self.assertEqual(self.t("open", n, "--force").returncode, 0, n)
        r = self.t("open", "g", "--force")
        self.assertEqual(r.returncode, 1)
        self.assertIn("seventh", r.stderr)
        self.assertEqual(len(self.t("list").stdout.splitlines()), 6)

    def test_corrupt_register_exits_2(self):
        reg = os.path.join(self.sess, "topics.tsv")
        put(reg, "🟦\tonly\tthree\n")
        r = self.t("list")
        self.assertEqual(r.returncode, 2)
        self.assertIn("corrupt register", r.stderr)
        put(reg, "🟫\tx\t\tn\tn\t0\n")
        r = self.t("open", "y")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown colour", r.stderr)

    def test_tag_finds_the_square_or_opens_a_topic_named_after_the_id(self):
        self.t("open", "alpha", "40-a")
        self.assertEqual(self.t("tag", "40-a").stdout.strip(), "🟦")
        self.assertEqual(self.t("tag", "50-z").stdout.strip(), "🟥")
        self.assertIn("50-z\t50-z", self.t("list").stdout)

    def test_lock_and_unlock_flip_the_flag(self):
        self.t("open", "alpha")
        self.t("lock", "alpha")
        self.assertTrue(self.t("list").stdout.rstrip().endswith("\t1"))
        self.t("unlock", "alpha")
        self.assertTrue(self.t("list").stdout.rstrip().endswith("\t0"))

    def test_hold_appends_and_digest_drains(self):
        self.t("open", "Alpha Topic")
        self.assertEqual(self.t("hold", "Alpha Topic", "verify PASS 40-a", "agents/state/reports/x.md").returncode, 0)
        self.t("hold", "🟦", "merged 40-a", "agents/state/reports/y.md")   # by square too
        f = os.path.join(self.sess, "held/alpha-topic.md")
        self.assertEqual(len(slurp(f).splitlines()), 2)
        out = self.t("digest", "Alpha Topic").stdout.splitlines()
        self.assertEqual(len(out), 2)
        self.assertIn(" · verify PASS 40-a · agents/state/reports/x.md", out[0])
        self.assertEqual(os.path.getsize(f), 0)
        self.assertEqual(self.t("digest", "Alpha Topic").stdout, "")


class Handoff(Tree):
    tools = ("handoff",)

    def setUp(self):
        super().setUp()
        put(os.path.join(self.d, "agents/bin/commit-push"), '#!/bin/sh\necho "$@" >> "%s/cp.log"\n' % self.d, EXE)
        put(os.path.join(self.d, "agents/lib/role.sh"), '#!/bin/sh\necho "${STUB_ROLE:-interactive}"\n', EXE)
        put(os.path.join(self.sess, "star-ADJ"), "adj-session-id\t* ADJ - x\n")

    def new(self, role="interactive", **kw):
        args = ["new", "--topic", "🟦 Plex", "--id", "40-plex", "--words", "-", "--what", "do it", "--oob", "no hand", "plex-fix"]
        return self.bin("handoff", *args, env=dict(self.env, STUB_ROLE=role), input="the owner says go\n", **kw)

    def test_new_numbers_writes_front_matter_commits_and_prints_pointer(self):
        r = self.new()
        self.assertEqual(r.returncode, 0, r.stderr)
        f = r.stdout.splitlines()[0]
        self.assertRegex(os.path.basename(f), r"^\d{4}-\d\d-\d\d-1-plex-fix\.md$")
        body = slurp(f)
        for want in ("id: 40-plex", "topic: 🟦 Plex", "status: open", "from: adj-session-id", "## the owner's words\nthe owner says go", "## What\ndo it", "## Out of bounds\nno hand"):
            self.assertIn(want, body)
        self.assertNotIn("## Go", body)
        self.assertIn("no coordinator live", r.stdout)
        self.assertIn(f, slurp(os.path.join(self.d, "cp.log")))
        self.assertIn("-m handoff: " + os.path.basename(f), slurp(os.path.join(self.d, "cp.log")))   # attribution: the subject handoff.py requires
        r2 = self.new()
        self.assertTrue(r2.stdout.splitlines()[0].endswith("-2-plex-fix.md"))
        put(os.path.join(self.sess, "star-COORD"), "coord-id\t* COORD - 2026-10-25\tcli\n")
        self.assertIn("handoff ready: ", self.new().stdout.splitlines()[-1])
        self.assertIn("* COORD - 2026-10-25", self.new().stdout)

    def test_refused_for_coordinator_and_strategist(self):
        for role in ("coordinator", "strategist"):
            r = self.new(role)
            self.assertEqual(r.returncode, 4, role)
            self.assertIn("may not write handoffs", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.d, "agents/state/handoffs")))

    def test_close_and_list(self):
        f = self.new().stdout.splitlines()[0]
        self.assertIn(f, self.bin("handoff", "list").stdout)
        self.assertEqual(self.bin("handoff", "close", f).returncode, 0)
        self.assertIn("status: closed", slurp(f))
        self.assertEqual(self.bin("handoff", "list").stdout, "")


OVERLORD = """# Overlord

## Open initiatives

| id | spec | brief | model | dispatched | status | report |
|---|---|---|---|---|---|---|
| `80-old` | 80 | `briefs/80-old.md` | sonnet | 10-24 | DISPATCHED | — |

## Ask the owner (A2 actions staged, decisions pending)

| # | asked | initiative | what | staged where | answer |
|---|---|---|---|---|---|
| 28 | 2026-10-01 | - | old ask | file | |

## Watching
- thing
"""


class Row(Tree):
    tools = ("row",)

    def setUp(self):
        super().setUp()
        put(os.path.join(self.d, "agents/state/overlord.md"), OVERLORD)
        put(os.path.join(self.d, "agents/bin/commit-push"),
            '#!/bin/sh\n# stub: -C repo -m msg path\ngit -C "$2" add -- "$5" && git -C "$2" commit -qm "$4" -- "$5"\n', EXE)
        for c in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
            run(["git", "-C", self.d, *c])
        self.git = lambda *a: run(["git", "-C", self.d, *a]).stdout

    def ov(self):
        return slurp(os.path.join(self.d, "agents/state/overlord.md"))

    def test_add_initiative_is_one_row_one_commit_and_clean(self):
        r = self.bin("row", "add-initiative", "80-new", "80 (M1)", "briefs/80-new.md", "sonnet", "10-25 coordinator", "DISPATCHED, report owed")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = [l for l in self.ov().splitlines() if l.startswith("| `80-")]
        self.assertEqual([l.split("`")[1] for l in rows], ["80-old", "80-new"])
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(len(self.git("log", "--format=%s").splitlines()), 2)
        self.assertIn("## Ask the owner", self.ov())

    def test_add_ask_lands_in_the_ask_table(self):
        r = self.bin("row", "add-ask", "62", "80-new", "decide X", "agents/state/asks/a.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.ov().splitlines()
        i = lines.index("| 28 | 2026-10-01 | - | old ask | file | |")
        self.assertRegex(lines[i + 1], r"^\| 62 \| \d{4}-\d\d-\d\d \| 80-new \| decide X \| agents/state/asks/a\.md \| \|$")

    def test_append_extends_the_status_cell_only(self):
        r = self.bin("row", "append", "80-old", "verify 5/5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| DISPATCHED · verify 5/5 | — |", self.ov())
        self.assertNotEqual(self.bin("row", "append", "99-none", "x").returncode, 0)

    def test_dirty_overlord_is_refused_and_untouched(self):
        p = os.path.join(self.d, "agents/state/overlord.md")
        with open(p, "a") as fh:
            fh.write("- half edit\n")
        before = self.ov()
        r = self.bin("row", "add-ask", "62", "x", "y", "z")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already dirty", r.stderr)
        self.assertEqual(self.ov(), before)

    def test_pipe_in_a_cell_is_refused(self):
        self.assertEqual(self.bin("row", "add-ask", "62", "x", "a | b", "z").returncode, 2)

    def test_failed_commit_reverts_only_rows_own_edit(self):   # overlord.md was clean at the start, so the checkout loses nothing of anyone else's
        put(os.path.join(self.d, "agents/bin/commit-push"), "#!/bin/sh\nexit 1\n", EXE)
        before = self.ov()
        r = self.bin("row", "add-ask", "62", "x", "y", "z")
        self.assertEqual(r.returncode, 1)
        self.assertIn("overlord.md restored", r.stderr)
        self.assertEqual(self.ov(), before)

    def test_push_failure_after_the_commit_is_success_and_reverts_nothing(self):   # F8: HEAD moved → warning, exit 0, no checkout
        put(os.path.join(self.d, "agents/bin/commit-push"),
            '#!/bin/sh\ngit -C "$2" add -- "$5" && git -C "$2" commit -qm "$4" -- "$5"\n'
            'printf -- "- sweep line during the push\\n" >> "$5"\nexit 1\n', EXE)
        r = self.bin("row", "add-ask", "62", "x", "y", "z")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING committed", r.stderr)
        self.assertIn("- sweep line during the push", self.ov())
        self.assertIn("| 62 |", self.git("show", "HEAD:agents/state/overlord.md"))

    def test_refused_commit_leaves_a_file_another_writer_touched(self):   # F8: HEAD unmoved, but the file is no longer only row's edit
        put(os.path.join(self.d, "agents/bin/commit-push"),
            '#!/bin/sh\nprintf -- "- sweep line during the commit\\n" >> "$5"\nexit 1\n', EXE)
        r = self.bin("row", "add-ask", "62", "x", "y", "z")
        self.assertEqual(r.returncode, 1)
        self.assertIn("LEFT as it is", r.stderr)
        self.assertIn("- sweep line during the commit", self.ov())

    def test_dirty_overlord_survives_a_refused_row(self):   # the other writer's edit is never checked out
        p = os.path.join(self.d, "agents/state/overlord.md")
        put(os.path.join(self.d, "agents/bin/commit-push"), "#!/bin/sh\nexit 1\n", EXE)
        with open(p, "a") as fh:
            fh.write("- half edit\n")
        r = self.bin("row", "append", "80-old", "x")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(self.ov().endswith("- half edit\n"))


class FinishNotice(unittest.TestCase):
    LOC = {"COORD": "local_00000000-0000-4000-8000-bafde89c041e", "ADJ": "local_00000000-0000-4000-8000-05d17100b346",
           "LORD": "local_00000000-0000-4000-8000-16fea16d024d"}

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fn-")
        self.sd = os.path.join(self.d, "agents/state/sessions")
        os.makedirs(os.path.join(self.d, "agents/state/runs"))
        os.makedirs(self.sd)
        put(os.path.join(self.d, "agents/bin/notify"), "#!/bin/sh\n--channel\n", EXE)
        self.agents = os.path.join(self.d, "agents.json")
        self.env = dict(GENV, FN_REPO=self.d, FN_SESSIONS=self.sd, FN_AGENTS_JSON=self.agents, STRATEGIST_NO_DEFER="1", FN_NOPUSH="1")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def star(self, role, f3=True):
        put(os.path.join(self.sd, "star-" + role), "%s\t* %s - day%s\n" % (self.LOC[role], role, "\tcli-" + role if f3 else ""))

    def live(self, *roles, status="idle"):
        put(self.agents, json.dumps([{"name": "* %s - day" % r, "status": status, "sessionId": "cli-" + r} for r in roles]))

    def fn(self, *extra, ident="80-thing"):
        return run([os.path.join(BIN, "finish-notice"), ident, "--dry-run", *extra], env=self.env).stdout

    def test_all_live_wakes_exactly_coord(self):
        for r in self.LOC:
            self.star(r)
        self.live("COORD", "ADJ", "LORD")
        out = self.fn()
        self.assertIn("would wake COORD", out)
        self.assertEqual(out.count("dry-run wake"), 1)
        self.assertIn(self.LOC["COORD"], out)

    def test_dead_coord_falls_through_to_adj_then_lord(self):
        for r in self.LOC:
            self.star(r)
        self.live("ADJ", "LORD")
        out = self.fn()
        self.assertIn("would wake ADJ", out)
        self.assertNotIn("would wake COORD", out)
        self.assertIn("star-COORD skipped", out)
        self.live("LORD")
        self.assertIn("would wake LORD", self.fn())

    def test_status_dead_counts_as_not_live(self):
        self.star("ADJ")
        self.live("ADJ", status="exited")
        out = self.fn()
        self.assertIn("no live starred session", out)
        self.assertNotIn("dry-run wake", out)

    def test_coord_alone_is_not_woken_without_an_adjutant(self):
        self.star("COORD")
        self.live("COORD")
        out = self.fn()
        self.assertNotIn("would wake COORD", out)
        self.assertIn("no adjutant live", out)
        self.assertNotIn("dry-run wake", out)

    def test_coord_without_field3_is_not_live(self):
        self.star("COORD", f3=False)
        self.star("ADJ")
        self.live("COORD", "ADJ")
        out = self.fn()
        self.assertNotIn("would wake COORD", out)
        self.assertIn("star-COORD skipped", out)
        self.assertIn("would wake ADJ", out)

    def test_liveness_is_by_session_id_not_title(self):
        self.star("COORD")
        self.star("ADJ")
        put(self.agents, json.dumps([{"name": "* COORD - day", "status": "idle", "sessionId": "someone-else"},
                                     {"name": "* ADJ - day", "status": "idle", "sessionId": "cli-ADJ"}]))
        out = self.fn()
        self.assertIn("star-COORD skipped", out)
        self.assertIn("would wake ADJ", out)

    def test_adj_without_field3_keeps_the_title_match(self):
        self.star("ADJ", f3=False)
        put(self.agents, json.dumps([{"name": "* ADJ - day", "status": "idle", "sessionId": "x"}]))
        self.assertIn("would wake ADJ", self.fn())

    def test_adj_without_field3_stale_title_still_wakes_dead_match_skips(self):   # r3 12c: ADJ/LORD fallback; COORD stays strict
        self.star("ADJ", f3=False)
        put(self.agents, json.dumps([{"name": "* ADJ - renamed", "status": "idle", "sessionId": "other"}]))
        self.assertIn("would wake ADJ", self.fn())   # no row matches the star's title/id: main would have sent, so does this
        put(self.agents, json.dumps([{"name": "* ADJ - day", "status": "exited", "sessionId": "x"}]))
        out = self.fn()
        self.assertIn("star-ADJ skipped", out)       # a matching row that is dead is still skipped
        self.assertNotIn("would wake ADJ", out)
        self.star("COORD", f3=False); self.star("ADJ")
        put(self.agents, json.dumps([{"name": "* COORD - day", "status": "idle", "sessionId": "cli-ADJ"}, {"name": "* ADJ - day", "status": "idle", "sessionId": "cli-ADJ"}]))
        out = self.fn()
        self.assertIn("star-COORD skipped", out)     # COORD without field 3 is never live
        self.assertNotIn("would wake COORD", out)

    def test_listing_failure_means_coord_not_live(self):
        self.star("COORD")
        self.star("ADJ")
        env = {k: v for k, v in self.env.items() if k != "FN_AGENTS_JSON"}
        out = run([os.path.join(BIN, "finish-notice"), "80-thing", "--dry-run"], env=env).stdout
        self.assertIn("star-COORD skipped", out)
        self.assertNotIn("would wake COORD", out)
        self.assertIn("would wake ADJ", out)

    def test_no_coord_star_is_todays_adj_behaviour(self):
        self.star("ADJ")
        self.live("ADJ")
        self.assertIn("would wake ADJ", self.fn())

    def test_stale_notice_with_newer_verify_record_is_dropped(self):
        rep = os.path.join(self.d, "agents/state/reports/80-thing-1.md")
        put(rep, "## Outcome: done\n")
        put(os.path.join(self.d, "agents/state/runs/80-thing.json"), json.dumps({"report": rep}))
        vrec = os.path.join(self.d, "agents/state/evals/reports/80-thing-1.verify.md")
        put(vrec, "PASS\n")
        os.utime(rep, (1000, 1000)); os.utime(vrec, (2000, 2000))
        self.star("ADJ"); self.live("ADJ")
        out = self.fn()
        self.assertIn("notice dropped", out)
        self.assertNotIn("would wake", out)
        os.utime(vrec, (500, 500))   # older verify record: the notice stands
        self.assertIn("would wake ADJ", self.fn())

    def test_real_wake_writes_a_framework_ledger_row_from_the_cli_cost(self):
        self.star("ADJ"); self.live("ADJ")
        fake = os.path.join(self.d, "fake-claude")
        put(fake, "#!/bin/sh\necho '{\"result\":\"SENT\",\"total_cost_usd\":0.0123,\"num_turns\":3,\"duration_ms\":2000}'\n", EXE)
        r = run([os.path.join(BIN, "finish-notice"), "80-thing"], env=dict(self.env, FN_CLAUDE=fake))
        self.assertIn("wake ok", r.stdout)
        rows = slurp(os.path.join(self.d, "agents/state/costs.tsv")).splitlines()
        f = rows[-1].split("\t")
        self.assertEqual((f[1], f[2], f[3], f[4], f[7]), ("finish-notice", "haiku", "3", "0.0123", "framework"))

    def test_real_wake_without_cost_json_books_the_estimate(self):
        self.star("ADJ"); self.live("ADJ")
        fake = os.path.join(self.d, "fake-claude")
        put(fake, "#!/bin/sh\necho SENT\n", EXE)
        run([os.path.join(BIN, "finish-notice"), "80-thing"], env=dict(self.env, FN_CLAUDE=fake))
        f = slurp(os.path.join(self.d, "agents/state/costs.tsv")).splitlines()[-1].split("\t")
        self.assertEqual((f[4], f[7]), ("0.02", "framework"))


class Ceiling(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="ceil-")
        self.env = dict(GENV, CEILING_FILE=os.path.join(self.d, "c.json"), CEILING_LEDGER=os.path.join(self.d, "costs.tsv"),
                        CEILING_USAGE=os.path.join(self.d, "usage.tsv"), CEILING_ROLES=os.path.join(self.d, "roles"), CEILING_DATE="2026-10-25")
        put(self.env["CEILING_FILE"], json.dumps({"live_roles_daily_usd": 10, "daily_usd": 25, "daily_turns": 500}))
        h = "ts\tid\tmodel\tturns\tcost_usd\tduration_s\tsubtype\torigin\n"
        put(self.env["CEILING_LEDGER"], h
            + "2026-10-25T09:00:00-05:00\tfinish-notice\thaiku\t3\t0.5\t2\tsuccess\tframework\n"
            + "2026-10-25T10:00:00-05:00\tfinish-notice\thaiku\t3\t0.25\t2\tsuccess\tframework\n"
            + "2026-10-24T10:00:00-05:00\tfinish-notice\thaiku\t3\t7\t2\tsuccess\tframework\n"      # yesterday
            + "2026-10-25T11:00:00-05:00\t40-x\tsonnet\t10\t99\t20\tsuccess\tunattended\n")        # not framework
        u = "day\tsession\tproject\trole\tlist_usd_on_day\n"
        put(self.env["CEILING_USAGE"], u
            + "2026-10-25\ts1\t-home-agent\tcoordinator\t1.0\n"                                   # role column
            + "2026-10-25\ts2\t-home-agent-sessions-roles-coordinator\tinteractive\t2.0\n"        # role folder project
            + "2026-10-25\ts3\t-home-agent-sessions\tinteractive\t0.5\n"                          # role file
            + "2026-10-25\ts4\t-home-agent-sessions\tinteractive\t99\n"                           # the adjutant: not live-role
            + "2026-10-24\ts1\t-home-agent\tcoordinator\t50\n")                                    # yesterday
        put(os.path.join(self.d, "roles/s3"), "strategist\n")
        put(os.path.join(self.d, "roles/s4"), "adjutant\n")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def ceil(self, *a, **env):
        return run([os.path.join(BIN, "ceiling"), "--live", *a], env=dict(self.env, **env))

    def test_exact_number_on_the_fixture_ledger(self):
        r = self.ceil("--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"date": "2026-10-25", "live_usd": 4.25, "live_cap": 10.0, "spent": False})
        self.assertIn("$4.25 of $10", self.ceil().stdout)

    def test_at_or_over_the_cap_exits_1(self):
        put(self.env["CEILING_FILE"], json.dumps({"live_roles_daily_usd": 4.25}))
        r = self.ceil("--json")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(json.loads(r.stdout)["spent"])

    def test_any_error_reads_as_spent(self):
        self.assertEqual(self.ceil(CEILING_USAGE=os.path.join(self.d, "missing.tsv")).returncode, 1)
        put(self.env["CEILING_FILE"], "{}")
        r = self.ceil()
        self.assertEqual(r.returncode, 1)
        self.assertIn("SPENT", r.stderr)

    def test_plain_ceiling_ignores_framework_rows(self):
        env = dict(self.env, AGENTS_REPO=self.d)
        put(os.path.join(self.d, "agents/state/ceiling.json"), json.dumps({"daily_usd": 25, "daily_turns": 500}))
        today = run(["date", "+%F"]).stdout.strip()
        put(os.path.join(self.d, "agents/state/costs.tsv"),
            "ts\tid\tmodel\tturns\tcost_usd\tduration_s\tsubtype\torigin\n%sT09:00:00-05:00\tfinish-notice\thaiku\t3\t5\t2\tsuccess\tframework\n" % today)
        r = run([os.path.join(BIN, "ceiling"), "--json"], env=env)
        j = json.loads(r.stdout)
        self.assertEqual((j["usd_used"], j["attended_usd"], j["attended_runs"]), (0, 0, 0))


class CeilingReservations(unittest.TestCase):   # F5/F7 (80-fv-protocol-fixes): reserved rows count until settled; a null settle keeps them
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="ceilr-")
        put(os.path.join(self.d, "agents/state/ceiling.json"), json.dumps({"daily_usd": 10, "daily_turns": 500}))
        self.t = run(["date", "+%F"]).stdout.strip() + "T09:00:00-05:00"

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def ceil(self, rows, *a):
        put(os.path.join(self.d, "agents/state/costs.tsv"), "ts\tid\tmodel\tturns\tcost_usd\tduration_s\tsubtype\torigin\n"
            + "".join(self.t + "\t" + "\t".join(r) + "\n" for r in rows))
        return run([os.path.join(BIN, "ceiling"), *a], env=dict(GENV, AGENTS_REPO=self.d))

    def j(self, rows):
        x = json.loads(self.ceil(rows, "--json").stdout); return x["usd_used"], x["usd_reserved"]

    def test_open_settled_and_failclosed_reservations(self):
        R = lambda k, usd: ["40-a", "opus", "null", usd, "null", "reserved", "unattended", k]
        self.assertEqual(self.j([R("k1", "5")]), (0, 5))                                                          # in flight
        self.assertEqual(self.j([R("k1", "5"), ["40-a", "opus", "9", "1.5", "60", "success", "unattended", "k1"]]), (1.5, 0))   # settled
        self.assertEqual(self.j([R("k1", "5"), ["40-a", "opus", "null", "null", "null", "no-result-event", "unattended", "k1"]]), (0, 5))  # F7
        self.assertEqual(self.j([R("k1", "5"), ["40-a", "opus", "0", "0", "0", "released", "unattended", "k1"]]), (0, 0))

    def test_reserve_is_zero_overshoot(self):
        rows = [["40-a", "opus", "3", "4", "60", "success", "unattended"], ["40-b", "opus", "null", "3", "null", "reserved", "unattended", "k2"]]
        self.assertEqual(self.ceil(rows, "--reserve", "3").returncode, 0)    # 4 + 3 + 3 = 10 <= 10
        self.assertEqual(self.ceil(rows, "--reserve", "3.01").returncode, 1)
        self.assertIn("$4.00 actual + $3.00 reserved", self.ceil(rows).stdout)


class UsagePlan(unittest.TestCase):
    def test_framework_line_and_attended_exclusion(self):
        d = tempfile.mkdtemp(prefix="plan-")
        try:
            import datetime
            day = datetime.date.today().isoformat()
            put(os.path.join(d, "ceiling.json"), json.dumps({"plan": "max-20x", "pro_multiplier": 20}))
            put(os.path.join(d, "usage.tsv"), "day\tsession\tagent\tmodel\tproject\trole\tlist_usd_on_day\n"
                + "%s\ta1\tmain\tm\t-p\tinteractive\t10\n" % day + "%s\tc1\tmain\tm\t-p\tcoordinator\t4\n" % day
                + "%s\tc2\tmain\tm\t-home-agent-sessions-roles-coordinator\tinteractive\t2\n" % day
                + "%s\to1\tmain\tm\t-p\toverseer\t6\n" % day)
            r = run([os.path.join(BIN, "usage"), "plan", "--json"], env=dict(GENV, USAGE_STATE=d))
            j = json.loads(r.stdout)
            self.assertEqual(j["attended"]["usd"], 10.0)
            self.assertEqual(j["attended"]["total_usd"], 22.0)
            self.assertEqual(j["framework"]["usd"], 6.0)
            self.assertIn("Framework", run([os.path.join(BIN, "usage"), "plan"], env=dict(GENV, USAGE_STATE=d)).stdout)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class RowStatusWords(Row):   # 2026-10-26 #10: a row never writes a status transition
    def test_add_initiative_status_must_be_dispatched(self):
        r = self.bin("row", "add-initiative", "80-new", "80", "briefs/80-new.md", "sonnet", "10-25", "DONE, merged")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_append_refuses_status_words(self):
        for t in ("MERGED 10-26", "closed", "now LIVE", "sent", "resolved", "move to Recently closed", "done"):
            self.assertEqual(self.bin("row", "append", "80-old", t).returncode, 2, t)
        self.assertEqual(self.bin("row", "append", "80-old", "verify 5/5 (undone? no)").returncode, 0)

    def test_append_allows_ordinary_words_in_free_text(self):   # review 11: "done"/"live" inside a sentence is not a transition
        for t in ("tests done on the worktree, waiting on review", "the live cluster was not touched", "nothing sent to anyone; resolved by hand is not claimed"):
            self.assertEqual(self.bin("row", "append", "80-old", t).returncode, 0, t)


class HandoffDeadline(unittest.TestCase):   # r3 12: every git call in _check shares one 9 s deadline; TimeoutExpired = not ok
    def test_expired_deadline_or_hung_git_reads_as_timed_out(self):
        import importlib.util, sys, time
        spec = importlib.util.spec_from_file_location("handoff_dl", os.path.join(AG, "lib/handoff.py"))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        m.DEADLINE = time.monotonic() - 100
        self.assertAlmostEqual(m.left(), 0.2, places=1)
        m._rel = lambda p, r: "x.md"
        def hung(args, **k): raise m.subprocess.TimeoutExpired(args, m.left())
        m._run = hung
        ok, why, fm = m._check("x.md")
        self.assertFalse(ok)
        self.assertIn("timed out", why)


class InstallSettings(unittest.TestCase):   # 2026-10-26 #2: install appends + de-duplicates, never replaces the arrays
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="install-")
        self.s = os.path.join(self.d, "settings.json")
        put(self.s, json.dumps({"model": "x", "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "/own/hook.sh"}]}],
                                                         "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "/own/ups.sh"}]}]},
                                "permissions": {"deny": ["Edit(~/.claude/settings.json)"]}}))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def merge(self, *frags):
        return run([os.path.join(BIN, "install"), "--merge-settings", self.s, *frags])

    def test_install_merge_appends_keeps_existing_and_is_idempotent(self):
        frags = (os.path.join(AG, "hooks/settings.hooks.json"), os.path.join(AG, "hooks/settings.role-guard.json"))
        r = self.merge(*frags)
        self.assertEqual(r.returncode, 0, r.stderr)
        once = slurp(self.s)
        j = json.loads(once)
        cmds = lambda ev: [h["command"] for g in j["hooks"][ev] for h in g["hooks"]]
        self.assertIn("/own/hook.sh", cmds("PreToolUse"))
        self.assertIn("/own/ups.sh", cmds("UserPromptSubmit"))
        self.assertTrue(any("guard-bash.sh" in c for c in cmds("PreToolUse")))
        self.assertTrue(any("role-guard-wrapper" in c for c in cmds("PreToolUse")))
        self.assertTrue(any("role-guard-wrapper" in c for c in cmds("UserPromptSubmit")))
        self.assertEqual(j["model"], "x")
        self.assertIn("Edit(~/.claude/settings.json)", j["permissions"]["deny"])
        self.assertIn("Write(~/.claude/settings.json)", j["permissions"]["deny"])
        self.assertEqual(self.merge(*frags).returncode, 0)
        self.assertEqual(slurp(self.s), once)   # run twice = no change
        self.merge(os.path.join(AG, "hooks/settings.hooks.json"))   # the plain hooks file alone never drops the role guard
        self.assertEqual(slurp(self.s), once)

    def test_install_check_reports_wiring_and_fails_only_with_the_flag(self):   # r3 12b
        env = dict(GENV, INSTALL_SETTINGS=self.s)
        chk = lambda *a: run([os.path.join(BIN, "install"), "--check", *a], env=env)
        self.assertIn("role-guard: not wired", chk().stdout)
        self.assertNotIn("FAIL " + self.s, chk().stdout)
        r = chk("--wire-role-guard")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("role-guard: not wired", r.stdout)
        self.merge(os.path.join(AG, "hooks/settings.role-guard.json"))
        self.assertIn("role-guard: wired", chk().stdout)
        self.assertNotIn("not wired", chk("--wire-role-guard").stdout)

    def test_wire_role_guard_replaces_old_command_backs_up_and_plain_install_does_not_wire(self):
        t = os.path.join(self.d, "tree")
        for f in ("bin/install", "bin/eval", "hooks/settings.role-guard.json", "hooks/role-guard.py", "hooks/role-guard-wrapper.sh", "hooks/guard-bash.sh", "lib/handoff.py"):
            os.makedirs(os.path.dirname(os.path.join(t, "agents", f)), exist_ok=True)
            if f == "bin/eval":
                put(os.path.join(t, "agents", f), "#!/bin/sh\necho '3/3 role cases match'\n", EXE)
            else:
                shutil.copy(os.path.join(AG, f), os.path.join(t, "agents", f))
        old = "sh -c '[ -f /x/role-guard-wrapper.sh ] && exec bash /x/role-guard-wrapper.sh; exit 0'"
        j = json.loads(slurp(self.s))
        j["hooks"]["PreToolUse"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": old}]})
        put(self.s, json.dumps(j))
        env = dict(GENV, INSTALL_SETTINGS=self.s, INSTALL_HOOKS_DIR=os.path.join(self.d, "hk"), ROLE_GUARD_STATE=os.path.join(self.d, "rgs"))
        r = run([os.path.join(t, "agents/bin/install"), "--wire-role-guard"], env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        j = json.loads(slurp(self.s))
        cmds = [h["command"] for ev in ("PreToolUse", "UserPromptSubmit") for g in j["hooks"][ev] for h in g["hooks"]]
        self.assertNotIn(old, cmds)
        self.assertEqual(sum("wrapper missing" in c for c in cmds), 2)
        self.assertIn("/own/hook.sh", cmds)
        self.assertTrue([f for f in os.listdir(self.d) if f.startswith("settings.json.bak-")])
        self.assertTrue(os.path.exists(os.path.join(self.d, "hk/role-guard.py")))
        before = slurp(self.s)
        self.assertEqual(run([os.path.join(t, "agents/bin/install"), "--wire-role-guard"], env=env).returncode, 0)
        self.assertEqual(slurp(self.s), before)   # idempotent

    def test_wrapper_missing_command_denies_role_folders_only(self):   # r3 #7: the settings command itself fails closed
        frag = json.loads(slurp(os.path.join(AG, "hooks/settings.role-guard.json")))
        for ev, event_name, key in (("PreToolUse", "PreToolUse", "hookSpecificOutput"), ("UserPromptSubmit", "UserPromptSubmit", "decision")):
            cmd = frag["hooks"][ev][0]["hooks"][0]["command"]
            self.assertIn("role-guard-wrapper.sh", cmd)
            cmd = cmd.replace("/home/agent/.claude/hooks/role-guard-wrapper.sh", os.path.join(self.d, "nonexistent.sh"))
            go = lambda cwd: subprocess.run(["sh", "-c", cmd], input=json.dumps({"hook_event_name": event_name, "cwd": cwd}), capture_output=True, text=True)
            r = go("/home/agent/sessions/roles/coordinator")
            self.assertEqual(r.returncode, 0)
            out = json.loads(r.stdout)
            self.assertIn(key, out)
            if ev == "PreToolUse":
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
            else:
                self.assertEqual(out["decision"], "block")
            self.assertIn("[role-guard] wrapper missing", r.stdout)
            for cwd in ("/home/agent/framework", "/home/agent/sessions/rolesx", "/tmp"):
                r = go(cwd)
                self.assertEqual((r.returncode, r.stdout), (0, ""), cwd)


class VerifyRoled(unittest.TestCase):   # 2026-10-26 #3: a roled caller's verify runs only what the read allowlist passes
    REPORT = ("# Report\n## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n"
              "| creds | `cat ~/.bws.env` | x |\n| lan | `curl http://1.2.3.4/x` | x |\n| plain | `echo hello` | `hello` |\n## Needs the owner\n")

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="verify-")
        os.makedirs(os.path.join(self.d, "agents/state/sessions"))
        self.rep = os.path.join(self.d, "r-1.md")
        put(self.rep, self.REPORT)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def go(self, **env):
        e = dict(GENV, AGENTS_REPO=self.d, ROLE_GUARD_STATE=os.path.join(self.d, "rgstate"), **env)
        r = run([os.path.join(BIN, "verify"), self.rep], env=e)
        return r, slurp(os.path.join(self.d, "agents/state/evals/reports/r-1.verify.md"))

    def test_verify_roled_refuses_credential_and_lan_rows(self):
        r, rec = self.go(AGENT_ROLE="coordinator")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = {l.split("|")[1].strip(): l.split("|")[2].strip() for l in rec.splitlines() if l.startswith("| ") and "Claim" not in l}
        self.assertEqual(rows, {"creds": "REFUSED", "lan": "REFUSED", "plain": "PASS"})
        self.assertNotIn("BWS_ACCESS_TOKEN", rec)

    def test_verify_unroled_keeps_the_blocklist(self):
        stub = os.path.join(self.d, "fake.md")
        put(stub, self.REPORT.replace("cat ~/.bws.env", "echo creds-stub").replace("curl http://1.2.3.4/x", "echo lan-stub"))
        self.rep = stub
        e = dict(GENV, AGENTS_REPO=self.d)
        r = run([os.path.join(BIN, "verify"), stub], env=e)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("REFUSED", slurp(os.path.join(self.d, "agents/state/evals/reports/fake.verify.md")))


if __name__ == "__main__":
    unittest.main()
