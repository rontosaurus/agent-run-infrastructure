"""agents/bin/merge on a throwaway git repo (80-coordinator-live): own-paths dirty check, class-F refusal, coordinator green checks,
behind-main rebase (clean -> re-verify, conflict -> goes up). Nothing here touches the live clone: AGENTS_REPO / MERGE_WT_ROOT /
STATUS_LOCK_FILE point at a temp dir, MERGE_NO_TAILS=1 skips eval report + strategist, verify and the handoff checker are stubs."""
import datetime, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, textwrap, unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

MERGE = Path(__file__).resolve().parents[3] / "agents/bin/merge"
ID = "80-demo"
SPEC = "roadmap/specs/80-demo.md"
REPORT = f"agents/state/reports/{ID}-1-1.md"
VREC = f"agents/state/evals/reports/{ID}-1-1.verify.md"

STUB_VERIFY = textwrap.dedent("""\
    #!/usr/bin/env bash
    # stub verify: <report> --wt <wt>; writes the record into $AGENTS_REPO like the real one writes into the live repo
    stem=$(basename "$1" .md); wt="$3"; mkdir -p "$AGENTS_REPO/agents/state/evals/reports"
    r=PASS; [ "${STUB_VERIFY:-pass}" = fail ] && r=FAIL
    printf 'commit: %s\\n| Claim | Result | Actual |\\n|---|---|---|\\n| c | %s | x |\\n' "$(git -C "$wt" rev-parse HEAD)" "$r" > "$AGENTS_REPO/agents/state/evals/reports/$stem.verify.md"
    echo "$r       c"
    # review 13: STUB_EXTRA_ROWS = "STATUS<TAB>claim" lines - rows the roled verify could not pass (REFUSED) or that failed; in the record and on stdout, in order
    [ -z "${STUB_EXTRA_ROWS:-}" ] || printf '%s\\n' "$STUB_EXTRA_ROWS" | while IFS=$'\t' read -r st cl; do
      printf '| %s | %s | roled caller, outside the read allowlist: x |\\n' "${cl:0:120}" "$st" >> "$AGENTS_REPO/agents/state/evals/reports/$stem.verify.md"; echo "$st     ${cl:0:70}"; done
    # R3 #15: merge's green re-run must find a COPY of kread (not a symlink) in its scratch AGENTS_REPO
    case "$AGENTS_REPO" in */fresh) [ -f "$AGENTS_REPO/agents/bin/kread" ] && [ ! -L "$AGENTS_REPO/agents/bin/kread" ] && [ -x "$AGENTS_REPO/agents/bin/kread" ] && echo copy > "${STUB_KREAD_MARK:-/dev/null}";; esac
    case "$AGENTS_REPO" in */fresh) [ -n "${STUB_FAIL_CLAIM:-}" ] && echo "FAIL     $STUB_FAIL_CLAIM";; esac; echo "-> $stem.verify.md"
    """)
STUB_HANDOFF = ("import os, sys\n"
                "if sys.argv[1] == 'field':\n"
                "    print({'id': os.environ.get('STUB_HANDOFF_ID', '80-demo'), 'reviews': os.environ.get('STUB_HANDOFF_REVIEWS', '')}.get(sys.argv[3], '')); sys.exit(0)\n"
                "sys.exit(0 if os.environ.get('STUB_HANDOFF', 'open') == 'open' else 1)\n")
SPEC_TXT = "# spec\nStatus: old\n## Design\nd1\n## Log\n- 2026-10-01 one\n"
VERIFY_OK = "| Claim | Result | Actual |\n|---|---|---|\n| a | PASS | x |\n| b | PASS (resolved: read the output) | y |\n"
REPORT_OK = "# r\n## Reviews obtained\n| Review | Verdict |\n|---|---|\n| security | **APPROVE** |\n## Attestations\n"
STEM = "80-demo-1-1"
ROW = "psx mount is read-only in the pod"      # a claim whose command a roled verify cannot run
ROW2 = "deploy carries the volume - romm-library-psx"
ATT_TABLE = ("| Claim | Verify with | Expected |\n|---|---|---|\n"
             f"| {ROW} | `kubectl -n games exec deploy/romm -- touch /romm/x` | ~Read-only |\n"
             f"| {ROW2} | `kubectl -n games get deploy romm -o jsonpath='{{.spec.x}}'` | ~psx |\n")
REPORT_ATT = REPORT_OK + ATT_TABLE


def git(cwd, *a, check=True):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=check, env=env)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="merge-test-"))
        self.repo, self.wtroot = self.tmp / "repo", self.tmp / "wt"
        self.repo.mkdir(); self.wtroot.mkdir()
        (self.tmp / "verify").write_text(STUB_VERIFY); (self.tmp / "verify").chmod(0o755)
        (self.tmp / "handoff.py").write_text(STUB_HANDOFF)
        self.env = {**os.environ, "AGENTS_REPO": str(self.repo), "MERGE_WT_ROOT": str(self.wtroot), "MERGE_NO_TAILS": "1",
                    "STATUS_LOCK_FILE": str(self.tmp / "lock"), "MERGE_VERIFY_BIN": str(self.tmp / "verify"),
                    "MERGE_HANDOFF_PY": str(self.tmp / "handoff.py"), "MERGE_DRIFT_BIN": "/bin/true", "MERGE_FV_TLA_BIN": "/bin/true", "MERGE_FV_ORACLE_BIN": "/bin/true",   # the fv checkers are stubbed (FvGate overrides)
                    
                    "AGENT_ROLE": "interactive", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        git(self.repo, "init", "-q", "-b", "main")
        self.write(self.repo, "README", "hello\n"); self.write(self.repo, "code.txt", "base\n"); self.write(self.repo, "other.txt", "o\n")
        self.write(self.repo, SPEC, SPEC_TXT); self.write(self.repo, "agents/state/.keep", "")
        self.commit(self.repo, "init")
        self.wt = self.wtroot / ID
        git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, base, rel, text):
        p = Path(base) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)

    def commit(self, cwd, msg):
        git(cwd, "add", "-A"); git(cwd, "commit", "-q", "-m", msg)

    def branch_work(self, files=None, report=REPORT_OK, verify=VERIFY_OK, spec=True, vrec=True):
        """code commit, then report + verify record (+ spec Status/Log) on init/<id> — the shape a finished overseer leaves."""
        for rel, txt in (files or {"code.txt": "changed\n"}).items():
            self.write(self.wt, rel, txt)
        self.commit(self.wt, "code")
        self.write(self.wt, REPORT, report)
        if vrec: self.write(self.wt, VREC, self.vtext(verify))
        if spec:
            self.write(self.wt, SPEC, "# spec\nStatus: new\n## Design\nd1\n## Log\n- 2026-10-01 one\n- 2026-10-25 two\n")
        self.commit(self.wt, "report")

    def head(self):
        return git(self.wt, "rev-parse", "HEAD").stdout.strip()

    @staticmethod
    def ts(hours_ago=0.0, minutes_ahead=0):   # a node1-local stamp as verify writes it (naive, to the second)
        t = datetime.datetime.now() - datetime.timedelta(hours=hours_ago) + datetime.timedelta(minutes=minutes_ahead)
        return t.isoformat(timespec="seconds")

    def drift_stub(self):
        log = self.tmp / "drift.out"
        stub = self.tmp / "drift"
        stub.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "' + str(log) + '"\n'); stub.chmod(0o755)
        return stub, log

    def vtext(self, body=VERIFY_OK, sha=None):   # read 7 #3: a verify record names the commit it was run at
        return f"commit: {sha or self.head()}\n" + body

    def merge(self, *args, role="interactive", **env):
        e = {**self.env, "AGENT_ROLE": role, **env}
        return subprocess.run([str(MERGE), ID, *args], capture_output=True, text=True, env=e, cwd=self.tmp)

    def merged(self):
        return git(self.repo, "rev-parse", "--verify", "-q", f"init/{ID}", check=False).returncode != 0


class OwnPaths(Base):
    def test_unrelated_dirty_file_does_not_block(self):
        self.branch_work()
        self.write(self.repo, "other.txt", "dirty\n")          # tracked, modified, not touched by the branch
        self.write(self.repo, "scratch.tmp", "x\n")             # untracked
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue(self.merged())
        self.assertEqual((self.repo / "code.txt").read_text(), "changed\n")
        self.assertEqual((self.repo / "other.txt").read_text(), "dirty\n")   # left alone

    def test_dirty_touched_file_blocks(self):
        self.branch_work()
        self.write(self.repo, "code.txt", "dirty\n")           # the branch touches code.txt
        r = self.merge()
        self.assertEqual(r.returncode, 1)
        self.assertIn("dirty", r.stderr); self.assertIn("code.txt", r.stderr)
        self.assertFalse(self.merged())

    def test_no_verify_record_refuses_and_waive_merges(self):
        self.write(self.wt, "code.txt", "changed\n"); self.commit(self.wt, "code")
        self.write(self.wt, REPORT, REPORT_OK); self.commit(self.wt, "report")
        r = self.merge()
        self.assertEqual(r.returncode, 1); self.assertIn("no verifier table", r.stderr)
        r = self.merge("--waive", "test")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())


class FPaths(Base):
    def test_f_path_refused_without_flag(self):
        self.branch_work({"agents/hooks/guard.sh": "#!/bin/sh\n"})
        r = self.merge()
        self.assertEqual(r.returncode, 1); self.assertIn("class-F", r.stderr); self.assertIn("agents/hooks/guard.sh", r.stderr)
        self.assertFalse(self.merged())

    def test_every_f_prefix_refused(self):
        for rel in (".claude/settings.json", "agents/personas/x.md", "agents/ROUTING.md", "agents/state/ceiling.json", "roadmap/ROADMAP.md",
                    "agents/prompts/x.md", "agents/state/handoffs/2026-10-25-1-x.md", "agents/bin/x", "agents/lib/x.py", "agents/eval/roles/cases.jsonl",
                    "agents/hooks/settings.hooks.json", "hosts/node1/roles/coordinator/CLAUDE.md", "agents/state/evals/reviews/80-demo-security.md"):
            with self.subTest(rel=rel):
                git(self.repo, "worktree", "remove", "--force", str(self.wt)); git(self.repo, "branch", "-D", f"init/{ID}")
                git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
                self.branch_work({rel: "x\n"})
                r = self.merge()
                self.assertEqual(r.returncode, 1, rel); self.assertIn("class-F", r.stderr)

    def test_idle_guard_json_is_class_f_exactly_like_ceiling_json(self):   # R4: a branch must not carry the idle guard's `close` switch into main
        for rel in ("agents/state/ceiling.json", "agents/state/idle-guard.json"):
            with self.subTest(rel=rel):
                git(self.repo, "worktree", "remove", "--force", str(self.wt), check=False); git(self.repo, "branch", "-D", f"init/{ID}", check=False)
                git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
                self.branch_work({rel: "{}\n"})
                r = self.merge()                                                     # a non-coordinator without --f-path-ok
                self.assertEqual(r.returncode, 1, rel); self.assertIn("class-F", r.stderr); self.assertIn(rel, r.stderr); self.assertFalse(self.merged())
                r = self.merge("--handoff", "agents/state/handoffs/h.md", role="coordinator")      # a coordinator: a hard "goes up", --f-path-ok or not
                self.assertEqual(r.returncode, 1, rel); self.assertIn("goes up", r.stderr); self.assertIn(rel, r.stderr); self.assertFalse(self.merged())
                r = self.merge("--handoff", "agents/state/handoffs/h.md", "--f-path-ok", "why", role="coordinator")
                self.assertEqual(r.returncode, 1, rel); self.assertIn("goes up", r.stderr)
        r = self.merge("--f-path-ok", "overmind review, the owner's go")                  # the flagged non-coordinator merge still works (idle-guard.json is on the branch now)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_f_path_ok_lets_a_non_coordinator_through(self):
        self.branch_work({"agents/hooks/guard.sh": "#!/bin/sh\n"})
        r = self.merge("--f-path-ok", "overmind review, the owner's go")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_coordinator_f_path_is_a_hard_refusal(self):
        self.branch_work({"agents/prompts/x.md": "x\n"})
        for extra in ([], ["--f-path-ok", "why"]):
            r = self.merge(*extra, "--handoff", "agents/state/handoffs/h.md", role="coordinator")
            self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr)
        self.assertFalse(self.merged())

    def test_spec80_design_section_change_is_f_but_status_log_is_not(self):
        # a branch of init id 80-* editing only Status/Log of spec 80 is fine; touching ## Design is class F
        spec80 = "roadmap/specs/80-agent-framework.md"
        git(self.repo, "worktree", "remove", "--force", str(self.wt)); git(self.repo, "branch", "-D", f"init/{ID}")
        self.write(self.repo, spec80, SPEC_TXT); self.commit(self.repo, "spec80")
        git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
        self.write(self.wt, spec80, "# spec\nStatus: new\n## Design\nd1\n## Log\n- 2026-10-01 one\n- two\n"); self.commit(self.wt, "log only")
        self.write(self.wt, REPORT, REPORT_OK); self.write(self.wt, VREC, self.vtext()); self.commit(self.wt, "report")
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stderr)
        # now a Design edit
        git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
        self.write(self.wt, spec80, "# spec\nStatus: new2\n## Design\nCHANGED\n## Log\n- 2026-10-01 one\n- two\n"); self.commit(self.wt, "design")
        self.write(self.wt, REPORT, REPORT_OK + "x\n"); self.write(self.wt, VREC, self.vtext(VERIFY_OK + "| z | PASS | z |\n")); self.commit(self.wt, "report")
        r = self.merge()
        self.assertEqual(r.returncode, 1); self.assertIn("Design section", r.stderr)


class CoordinatorGreen(Base):
    """r2 (2026-10-26): for a coordinator the verify record and the reviews come from main (files the overseer cannot write)."""
    def setUp(self):
        super().setUp()
        self.write(self.repo, f"agents/state/runs/{ID}.json", '{"handoff": "agents/state/handoffs/h.md"}')
        self.write(self.repo, "agents/state/sessions/star-COORD", "x\ty\tcsid\tz\n")   # r3 E: 3rd field = the coordinator's session id
        self.tr_dir, self.meta_type = "csid", None   # None -> the meta says the persona the file is for

    def go(self, *extra, **kw):
        return self.merge("--handoff", "agents/state/handoffs/h.md", *extra, role="coordinator", **kw)

    def branch_work(self, files=None, report=REPORT_OK, verify=VERIFY_OK, spec=True, reviews=None, vrec_main=True, forged=False, reuse=None):
        super().branch_work(files, report, verify, spec, vrec=False)
        if vrec_main: self.write(self.repo, VREC, self.vtext(verify))
        if vrec_main:
            git(self.repo, "add", VREC); git(self.repo, "commit", "-q", "--allow-empty", "-m", "coordinator: verify record")
        sha = self.head()
        for i, (p, v) in enumerate(({"security": "**APPROVE**"} if reviews is None else reviews).items()):
            v, extra = v if isinstance(v, tuple) else (v, "")   # (verdict, extra body lines), e.g. a `Changes closed:` line
            aid = "a%016x" % (0xabc0 + (0 if p == reuse else i))
            persona = re.sub(r"-r[0-9]+$", "", p)            # `security-r2` is round 2 of the security review: same persona, same agent type
            self.write(self.tmp, f"tr/proj/{self.tr_dir}/subagents/agent-{aid}.jsonl", self.transcript(v.strip("*"), said="" if forged else extra))
            if self.meta_type != "none":
                self.write(self.tmp, f"tr/proj/{self.tr_dir}/subagents/agent-{aid}.meta.json", '{"agentType": "%s"}' % (self.meta_type or persona))
            self.write(self.repo, f"agents/state/evals/reviews/{ID}-{p}.md", f"# review\nagent: {aid}\ncommit: {sha}\nVerdict: {v}\n{extra}why\n")
            git(self.repo, "add", f"agents/state/evals/reviews/{ID}-{p}.md"); git(self.repo, "commit", "-q", "--allow-empty", "-m", f"review: {ID} {p}")

    @staticmethod
    def transcript(v, tool_input=None, said=""):   # the real shape: one json object per line, content blocks; verdict in the final assistant text
        a = lambda blocks: json.dumps({"type": "assistant", "message": {"role": "assistant", "content": blocks}}) + "\n"
        out = ""
        if tool_input: out += a([{"type": "tool_use", "name": "Bash", "input": {"command": tool_input}}])
        return out + a([{"type": "text", "text": "Reviewed.\n\nVerdict: %s\n%s" % (v, said)}])

    def merge(self, *args, **env):
        return super().merge(*args, **{"MERGE_TRANSCRIPTS": str(self.tmp / "tr"), **env})

    def test_backdated_code_commit_after_reviewed_sha_refused(self):   # read 7 #3: the date is the overseer's to forge, the sha is not
        self.branch_work()
        self.write(self.wt, "code2.txt", "later\n"); git(self.wt, "add", "-A")
        git(self.wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "late code", "--date=@1000000000 +0000")   # backdated
        self.write(self.repo, VREC, self.vtext())   # a verify record bound to the new head, so only the review is stale
        git(self.repo, "add", VREC); git(self.repo, "commit", "-q", "-m", "verify again")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("stale", r.stderr); self.assertIn("code2.txt", r.stderr)

    def test_docs_only_commit_after_reviewed_sha_accepted(self):
        self.branch_work()
        self.write(self.wt, "docs/note.md", "n\n"); self.commit(self.wt, "docs")
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_review_without_commit_line_refused(self):
        self.branch_work()
        f = self.repo / f"agents/state/evals/reviews/{ID}-security.md"
        f.write_text("".join(l for l in f.read_text().splitlines(True) if not l.startswith("commit:")))
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-q", "-m", f"review: {ID} security")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("commit: <40-hex sha>", r.stderr); self.assertFalse(self.merged())

    def test_review_commit_not_on_branch_refused(self):
        self.branch_work()
        f = self.repo / f"agents/state/evals/reviews/{ID}-security.md"
        f.write_text(f.read_text().replace(self.head(), "0123456789abcdef0123456789abcdef01234567"))
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-q", "-m", f"review: {ID} security")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("does not exist", r.stderr)

    def test_verify_record_without_commit_line_refused(self):
        self.branch_work()
        self.write(self.repo, VREC, VERIFY_OK); git(self.repo, "add", VREC); git(self.repo, "commit", "-q", "-m", "no sha")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("no verifier table", r.stderr)

    def test_transcript_verdict_only_from_final_assistant_text(self):   # read 7 #4
        self.branch_work(reviews={})
        aid = "a%016x" % 0xabc0
        self.write(self.tmp, f"tr/proj/csid/subagents/agent-{aid}.jsonl", self.transcript("BLOCK", tool_input="echo Verdict: APPROVE"))
        self.write(self.tmp, f"tr/proj/csid/subagents/agent-{aid}.meta.json", '{"agentType": "security"}')
        self.write(self.repo, f"agents/state/evals/reviews/{ID}-security.md", f"agent: {aid}\ncommit: {self.head()}\nVerdict: APPROVE\n")
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-q", "-m", f"review: {ID} security")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("the transcript's verdict (BLOCK) is not the file's (APPROVE)", r.stderr); self.assertFalse(self.merged())

    def test_review_without_review_commit_or_transcript_goes_up(self):   # read 5 R1 + E
        self.branch_work(reviews={})
        self.write(self.repo, f"agents/state/evals/reviews/{ID}-security.md", "Verdict: APPROVE\n"); self.write(self.repo, "x.txt", "x\n")
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-q", "-m", "forged")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("review:", r.stderr); self.assertIn("transcript", r.stderr)

    def test_diff_content_loadbalancer_needs_security(self):   # read 5 D
        self.branch_work({"k8s/x/service.yaml": "spec:\n  type: LoadBalancer\n"}, report=REPORT_OK.replace("security", "notes"), reviews={})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("required review security", r.stderr)

    def test_report_table_alone_never_satisfies_a_review(self):
        self.branch_work(reviews={})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("required review security", r.stderr); self.assertFalse(self.merged())

    def test_handoff_reviews_field_and_internet_path_add_requirements(self):
        self.branch_work(report=REPORT_OK.replace("security", "notes"), reviews={"security": "APPROVE"})
        r = self.go(STUB_HANDOFF_REVIEWS="security, on-call")
        self.assertEqual(r.returncode, 1); self.assertIn("required review on-call", r.stderr)

    def test_internet_path_needs_security(self):
        self.branch_work({"k8s/traefik/x.yaml": "x\n"}, report=REPORT_OK.replace("security", "notes"), reviews={})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("required review security", r.stderr)

    def test_handoff_of_another_initiative_goes_up(self):
        self.branch_work()
        r = self.go(STUB_HANDOFF_ID="80-other")
        self.assertEqual(r.returncode, 1); self.assertIn("authorises its own work only", r.stderr); self.assertFalse(self.merged())

    def test_handoff_must_be_the_one_dispatch_recorded(self):
        self.branch_work()
        r = self.merge("--handoff", "agents/state/handoffs/other.md", role="coordinator")
        self.assertEqual(r.returncode, 1); self.assertIn("dispatch recorded", r.stderr)
        os.remove(self.repo / f"agents/state/runs/{ID}.json")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("dispatch recorded", r.stderr); self.assertFalse(self.merged())

    def test_verify_record_on_the_branch_does_not_count(self):
        self.branch_work(vrec_main=False)
        self.write(self.wt, VREC, VERIFY_OK); self.commit(self.wt, "overseer's own record")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("no verifier table", r.stderr); self.assertFalse(self.merged())

    def test_meta_agenttype_mismatch_refused(self):   # r3 E
        self.meta_type = "on-call"; self.branch_work()
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("transcript agentType on-call is not the persona security", r.stderr); self.assertFalse(self.merged())

    def test_missing_meta_refused(self):
        self.meta_type = "none"; self.branch_work()
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("meta.json", r.stderr); self.assertFalse(self.merged())

    def test_transcript_in_another_session_dir_refused(self):   # r3 E
        self.tr_dir = "othersid"; self.branch_work()
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("not under the coordinator's session dir", r.stderr); self.assertFalse(self.merged())

    def test_no_coordinator_sid_refused(self):
        self.branch_work(); (self.repo / "agents/state/sessions/star-COORD").unlink()
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("no coordinator session id", r.stderr); self.assertFalse(self.merged())

    def test_matching_persona_and_dir_accepted(self):
        self.branch_work(reviews={"security": "APPROVE", "on-call": "APPROVE"}, report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_verify_pass_edited_over_fresh_fail_refused(self):   # r3 H: FAIL edited to PASS in the record
        self.branch_work()   # the stub fails only in merge's scratch "fresh" run, not in the post-rebase re-verify
        r = self.go(STUB_FAIL_CLAIM="a")
        self.assertEqual(r.returncode, 1); self.assertIn("fresh verify run", r.stderr); self.assertFalse(self.merged())

    def test_verify_fail_named_in_resolution_accepted(self):
        self.branch_work(verify=VERIFY_OK + "\n## Resolution (overmind)\n- a -> PASS by hand: the output was read.\n")
        r = self.go(STUB_FAIL_CLAIM="a")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_all_green_merges(self):
        self.branch_work()
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_waive_denied(self):
        self.branch_work()
        r = self.merge("--waive", "x", "--handoff", "h.md", role="coordinator")
        self.assertEqual(r.returncode, 1); self.assertIn("denied to the coordinator", r.stderr)

    def test_handoff_required_and_must_be_open(self):
        self.branch_work()
        r = self.merge(role="coordinator")
        self.assertEqual(r.returncode, 1); self.assertIn("--handoff", r.stderr)
        r = self.go(STUB_HANDOFF="closed")
        self.assertEqual(r.returncode, 1); self.assertIn("not open", r.stderr); self.assertFalse(self.merged())

    def test_verify_row_not_pass_goes_up(self):
        self.branch_work(verify=VERIFY_OK + "| c | CHECK | unresolved |\n")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("CHECK", r.stderr); self.assertFalse(self.merged())

    def test_review_not_exactly_approve_goes_up(self):
        for verdict in ("APPROVE WITH CHANGES", "CONCERN", "BLOCK"):
            with self.subTest(verdict=verdict):
                git(self.repo, "worktree", "remove", "--force", str(self.wt)); git(self.repo, "branch", "-D", f"init/{ID}", check=False)
                git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
                self.branch_work(reviews={"security": verdict})
                r = self.go()
                self.assertEqual(r.returncode, 1, verdict); self.assertIn("goes up", r.stderr); self.assertIn(verdict, r.stderr)

    def test_newest_round_counts_a_later_approve_beats_an_earlier_block(self):   # 2026-11-04 (a)
        self.branch_work(reviews={"security": "BLOCK", "security-r2": "APPROVE"})
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_a_replaced_block_round_is_a_drift_line(self):   # security read: superseding a BLOCK is allowed, never silent
        stub = self.tmp / "drift-stub"; log = self.tmp / "drift-args"
        stub.write_text('#!/bin/sh\nprintf "%%s\\n" "$*" >> %s\n' % log); stub.chmod(0o755)
        self.branch_work(reviews={"security": "BLOCK", "security-r2": "APPROVE"})
        r = self.go(MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("replaced", log.read_text()); self.assertIn("BLOCK", log.read_text())

    def test_newest_round_counts_a_later_block_beats_an_earlier_approve(self):
        self.branch_work(reviews={"security": "APPROVE", "security-r2": "BLOCK"})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("security-r2.md", r.stderr); self.assertIn("BLOCK", r.stderr); self.assertFalse(self.merged())

    def test_highest_round_number_wins_numerically_not_alphabetically(self):   # r10 > r9
        self.branch_work(reviews={"security-r9": "APPROVE", "security-r10": "BLOCK", "security": "APPROVE"})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("security-r10.md", r.stderr); self.assertFalse(self.merged())

    def test_awc_with_changes_closed_line_passes_for_a_non_security_persona(self):   # 2026-11-04 (b)
        self.branch_work(reviews={"security": "APPROVE", "on-call": ("APPROVE WITH CHANGES", "Changes closed: re-read the unit file, the restart line is in\n")},
                         report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    def test_changes_closed_line_only_in_the_file_is_refused(self):   # security read: the coordinator writes the file; the line must be the reviewer's
        self.branch_work(reviews={"security": "APPROVE", "on-call": ("APPROVE WITH CHANGES", "Changes closed: done\n")}, forged=True,
                         report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("not the reviewer's own", r.stderr); self.assertFalse(self.merged())

    def test_a_review_file_rewritten_in_place_is_refused(self):   # security re-read: an overwrite has no older round to compare
        self.branch_work()
        f = f"agents/state/evals/reviews/{ID}-security.md"
        self.write(self.repo, f, (self.repo / f).read_text() + "edited\n")
        git(self.repo, "add", f); git(self.repo, "commit", "-q", "-m", f"review: {ID} security")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("rewritten in place", r.stderr); self.assertFalse(self.merged())

    def test_a_new_round_may_not_reuse_the_older_rounds_reviewer(self):   # security read: r2 citing r1's transcript
        self.branch_work(reviews={"security": "APPROVE", "security-r2": "APPROVE"}, reuse="security-r2")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("already signed the older round", r.stderr); self.assertFalse(self.merged())

    def test_awc_without_changes_closed_line_refused_for_a_non_security_persona(self):
        self.branch_work(reviews={"security": "APPROVE", "on-call": "APPROVE WITH CHANGES"}, report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("without a `Changes closed:", r.stderr); self.assertFalse(self.merged())

    def test_awc_with_an_empty_changes_closed_line_refused(self):
        self.branch_work(reviews={"security": "APPROVE", "on-call": ("APPROVE WITH CHANGES", "Changes closed:\n")}, report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("without a `Changes closed:", r.stderr); self.assertFalse(self.merged())

    def test_changes_closed_line_in_an_older_round_does_not_carry_to_the_newest(self):
        self.branch_work(reviews={"security": "APPROVE", "on-call": ("APPROVE WITH CHANGES", "Changes closed: x\n"), "on-call-r2": "APPROVE WITH CHANGES"},
                         report=REPORT_OK.replace("| security |", "| on-call |\n| security |"))
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("on-call-r2.md", r.stderr); self.assertFalse(self.merged())

    def test_security_awc_refused_even_with_a_changes_closed_line(self):   # 2026-11-04 (c)
        self.branch_work(reviews={"security": ("APPROVE WITH CHANGES", "Changes closed: re-read everything\n")})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("is not APPROVE", r.stderr); self.assertFalse(self.merged())

    def test_security_round_two_awc_refused(self):
        self.branch_work(reviews={"security": "BLOCK", "security-r2": ("APPROVE WITH CHANGES", "Changes closed: ok\n")})
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("security-r2.md", r.stderr); self.assertFalse(self.merged())

    def test_spec_status_and_log_must_change(self):
        self.branch_work(spec=False)
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("Status", r.stderr); self.assertFalse(self.merged())

    def test_spec_status_changed_but_no_log_line_refused(self):
        self.branch_work(spec=False)
        self.write(self.wt, SPEC, "# spec\nStatus: new\n## Design\nd1\n## Log\n- 2026-10-01 one\n"); self.commit(self.wt, "status only")
        r = self.go()
        self.assertEqual(r.returncode, 1); self.assertIn("Log", r.stderr)


    # ---- review 13 (2026-10-28): attended evidence recorded on main stands in for the rows a roled verify cannot run ----------------------
    def rec_body(self, rows, title_ts=None, extra=""):
        """main's committed record: title line (the header stamp), the stub's own PASS row `c`, then `rows`."""
        return (f"# Verifier record — {STEM} — {title_ts or self.ts(1)}\n{extra}| Claim | Result | Actual |\n|---|---|---|\n| c | PASS | x |\n" + rows)

    def refused(self, *claims, status="REFUSED"):
        return {"STUB_EXTRA_ROWS": "\n".join(f"{status}\t{c}" for c in claims)}

    def attended_case(self, rows, title_ts=None, extra="", report=REPORT_ATT, claims=(ROW,), status="REFUSED", **kw):
        self.branch_work(report=report, verify=self.rec_body(rows, title_ts, extra))
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(*claims, status=status), **kw)
        return r, log

    BYHAND = f"| {ROW} | PASS | by hand (adjutant, ask 3 R3.1): touch: /romm/x: Read-only file system |\n"

    def test_attended_pass_on_main_is_accepted_and_one_drift_line_written(self):
        r, log = self.attended_case(self.BYHAND)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertTrue(self.merged())
        self.assertRegex(r.stdout, rf"accepted from main: {ROW} \(attended, \d{{4}}-\d\d-\d\dT")
        self.assertEqual(log.read_text().splitlines(), [f"waived-verify {ID} merge accepted 1 attended row(s) from main for {STEM}"])
        rec = git(self.repo, "show", f"main:{VREC}").stdout            # the record that travelled shows where the PASS came from
        self.assertIn(f"| {ROW} | PASS | accepted from main (attended, ", rec); self.assertIn("by hand (adjutant, ask 3 R3.1)", rec)
        self.assertEqual(git(self.repo, "status", "--porcelain", "--untracked-files=no").stdout.strip(), "")

    def test_timeout_row_is_treated_like_refused_never_as_pass(self):   # 2026-10-29: verify's TIMEOUT word
        r, log = self.attended_case(self.BYHAND, status="TIMEOUT")             # with attended evidence on main: accepted, as a REFUSED row would be
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertTrue(self.merged())
        self.assertRegex(r.stdout, rf"accepted from main: {ROW} \(attended")

    def test_timeout_row_without_evidence_goes_up(self):
        r, log = self.attended_case("", status="TIMEOUT")
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertFalse(self.merged())

    def test_as_of_stamp_on_the_row_beats_an_old_title_stamp(self):
        r, _ = self.attended_case(f"| {ROW} | PASS | by hand (adjutant) as of {self.ts(2)}: ok |\n", title_ts=self.ts(50))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

    def test_stale_as_of_stamp_on_the_row_beats_a_fresh_title_stamp(self):
        r, log = self.attended_case(f"| {ROW} | PASS | by hand (adjutant) as of {self.ts(30)}: ok |\n", title_ts=self.ts(1))
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("older than 24 h", r.stderr)
        self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def reset_branch(self):   # for a second scenario in one test after a REFUSAL (the worktree and branch are still there)
        git(self.repo, "worktree", "remove", "--force", str(self.wt), check=False); git(self.repo, "branch", "-D", f"init/{ID}", check=False)
        git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")

    def test_record_older_than_24h_refused(self):
        r, log = self.attended_case(self.BYHAND, title_ts=self.ts(25))
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("not accepted from main: REFUSED", r.stderr)
        self.assertFalse(self.merged()); self.assertFalse(log.exists())
        self.assertEqual(git(self.repo, "status", "--porcelain", "--untracked-files=no").stdout.strip(), "")   # no stray record left in main's tree

    def test_future_dated_stamp_refused(self):
        r, log = self.attended_case(self.BYHAND, title_ts=self.ts(0, minutes_ahead=120))
        self.assertEqual(r.returncode, 1); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_missing_record_on_main_refused(self):
        self.branch_work(report=REPORT_ATT, vrec_main=False)          # reviews moved main, so the branch is behind: the rebase path runs
        self.write(self.wt, VREC, self.vtext(self.rec_body(self.BYHAND))); self.commit(self.wt, "the branch's own record is not main's")
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW))
        self.assertEqual(r.returncode, 1); self.assertIn("no verify record", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_row_absent_from_main_record_or_not_pass_refused(self):
        r, log = self.attended_case(self.BYHAND, claims=(ROW2,))          # main covers ROW, the refused row is ROW2
        self.assertEqual(r.returncode, 1); self.assertIn("no row with this claim", r.stderr); self.assertFalse(self.merged())
        self.reset_branch()
        r, log = self.attended_case(f"| {ROW} | FAIL | by hand (adjutant): it failed |\n")
        self.assertEqual(r.returncode, 1); self.assertIn("not PASS", r.stderr)

    def test_plain_pass_without_attended_attribution_refused(self):
        r, log = self.attended_case(f"| {ROW} | PASS | Read-only file system |\n")
        self.assertEqual(r.returncode, 1); self.assertIn("no attended attribution", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    PLAIN = f"| {ROW} | PASS | Read-only file system |\n"

    def test_caller_header_is_attribution(self):
        r, log = self.attended_case(self.PLAIN, extra=f"caller: adjutant \u00b7 {self.ts(1, 0)}\n")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertEqual(len(log.read_text().splitlines()), 1)

    def test_coordinators_own_caller_header_is_not(self):
        r, log = self.attended_case(self.PLAIN, extra=f"caller: coordinator \u00b7 {self.ts(1, 0)}\n")
        self.assertEqual(r.returncode, 1); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_resolved_by_the_adjutant_line_is_attribution_dated_by_the_title(self):
        r, _ = self.attended_case(self.PLAIN, extra="Rows below were resolved by the adjutant on the spot.\n")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

    def test_only_a_refused_row_can_stand_on_an_attended_pass(self):
        for st in ("FAIL", "CHECK", "SKIP"):
            with self.subTest(status=st):
                self.reset_branch()
                r, log = self.attended_case(self.BYHAND, status=st)
                self.assertEqual(r.returncode, 1, st); self.assertIn("goes up", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_report_row_changed_since_the_record_refused(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND))
        self.write(self.wt, REPORT, REPORT_ATT.replace("~Read-only", "~anything")); self.commit(self.wt, "edit the expectation after the by-hand run")
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW))
        self.assertEqual(r.returncode, 1); self.assertIn("changed since the attended evidence reached main", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_record_bound_to_an_older_commit_with_code_after_it_refused(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND))
        self.write(self.wt, "code2.txt", "later\n"); self.commit(self.wt, "code after the by-hand run")
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW))
        self.assertEqual(r.returncode, 1); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def waiver(self, claim=ROW2, reason="expectation is stale: the Job completed", who="adjutant", t=None, sep="—"):
        return f"waiver: {claim} {sep} {reason} {sep} {who} {t or self.ts(1)}\n"

    def test_waiver_line_accepts_a_stale_expectation_and_names_itself_in_the_drift_line(self):
        row = f"| {ROW2} | FAIL | expected 1 active, got 0 |\n"
        r, log = self.attended_case(row + "\n" + self.waiver(), claims=(ROW2,), status="FAIL")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertTrue(self.merged())
        self.assertIn(f"accepted from main: {ROW2} (waiver by adjutant, ", r.stdout)
        (line,) = log.read_text().splitlines()
        self.assertIn(f"waived-verify {ID} merge accepted 0 attended row(s) and 1 waiver(s) from main for {STEM}; waived: {ROW2} — expectation is stale: the Job completed — adjutant ", line)
        rec = git(self.repo, "show", f"main:{VREC}").stdout
        self.assertIn(f"| {ROW2} | PASS | waived by adjutant ", rec); self.assertIn("(this run: FAIL)", rec)

    def test_waiver_covers_a_refused_row_and_the_stored_refused_row_in_the_green_check(self):
        row = f"| {ROW2} | REFUSED | roled caller, outside the read allowlist |\n"
        r, log = self.attended_case(row + self.waiver(sep="-"), claims=(ROW2,))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertIn("waived by the adjutant on main", r.stderr)

    def test_waiver_that_is_stale_wrong_role_unreasoned_or_for_another_row_refused(self):
        row = f"| {ROW2} | FAIL | expected 1 active, got 0 |\n"
        for name, w in (("stale", self.waiver(t=self.ts(25))), ("coordinator", self.waiver(who="coordinator")),
                        ("no reason", f"waiver: {ROW2} — adjutant {self.ts(1)}\n"), ("other row", self.waiver(claim=ROW)),
                        ("future", self.waiver(t=self.ts(0, minutes_ahead=180)))):
            with self.subTest(case=name):
                self.reset_branch()
                r, log = self.attended_case(row + "\n" + w, claims=(ROW2,), status="FAIL")
                self.assertEqual(r.returncode, 1, name); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_waiver_never_covers_a_skip_row(self):
        row = f"| {ROW2} | SKIP | unresolved placeholder <wt> |\n"
        r, log = self.attended_case(row + self.waiver(), claims=(ROW2,), status="SKIP")
        self.assertEqual(r.returncode, 1); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    # ---- R3 #15: the green re-run has kread; every stored PASS it did not re-run is recorded; "attended" only with attribution ----------------------------------
    def test_green_rerun_gets_a_copy_of_kread_not_a_symlink(self):
        mark = self.tmp / "kread-mark"
        self.branch_work(verify=self.rec_body(""))
        r = self.go(STUB_KREAD_MARK=str(mark))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(mark.read_text().strip(), "copy")

    def stored_not_rerun(self, status=None, claims=(ROW,), actual="Read-only file system", title_ts=None, extra=""):
        row = f"| {ROW} | PASS | {actual} |\n"
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(row, title_ts, extra))
        git(self.wt, "merge", "-q", "--no-edit", "main")
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **(self.refused(*claims, status=status) if status else {}))
        return r, log

    def assert_stored_not_rerun(self, status, claims):
        r, log = self.stored_not_rerun(status, claims)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged()); (line,) = log.read_text().splitlines()
        self.assertIn("accepted 0 attended row(s) and 1 stored PASS row(s) not re-run from main's record", line)
        self.assertIn(f"stored PASS, not re-run: {ROW}", line); self.assertNotIn("attended: ", line)

    def test_stored_pass_with_fresh_check_is_recorded_as_not_re_run(self):
        self.assert_stored_not_rerun("CHECK", (ROW,))

    def test_stored_pass_with_fresh_skip_is_recorded_as_not_re_run(self):
        self.assert_stored_not_rerun("SKIP", (ROW,))

    def test_stored_pass_with_no_fresh_row_at_all_is_recorded_as_not_re_run(self):
        self.assert_stored_not_rerun(None, ())

    def test_stored_pass_with_a_plain_actual_and_fresh_refused_is_not_called_attended(self):
        r, log = self.stored_not_rerun("REFUSED", actual="Read-only file system")
        self.assertEqual(r.returncode, 0, r.stderr); (line,) = log.read_text().splitlines()
        self.assertIn("1 stored PASS row(s) not re-run", line); self.assertNotIn("attended: ", line)

    def test_a_row_with_attribution_inside_the_window_is_labelled_attended(self):
        r, log = self.stored_not_rerun("REFUSED", actual="by hand (adjutant): ok")
        self.assertEqual(r.returncode, 0, r.stderr); (line,) = log.read_text().splitlines()
        self.assertIn("accepted 1 attended row(s) from main's record", line); self.assertIn(f"attended: {ROW}", line)

    def test_a_row_with_attribution_older_than_24h_is_accepted_as_before_but_not_called_attended(self):
        r, log = self.stored_not_rerun("REFUSED", actual="by hand (adjutant): ok", title_ts=self.ts(30))
        self.assertEqual(r.returncode, 0, r.stderr); (line,) = log.read_text().splitlines()
        self.assertIn("accepted 0 attended row(s) and 1 stored PASS row(s) not re-run", line); self.assertNotIn("attended: ", line)

    LONGROW = "abcd - efgh - ijkl - mnop - qrst - uvwx - yzab - cdef - ghij - klmn - opqr - stuv - wxyz - abcd - efgh - ijkl - mnop - qrst"   # 118 chars, few alnum per 70

    def test_a_punctuation_heavy_claim_is_still_matched_to_its_fresh_row(self):   # stdout prints claim[:70]: its 50-alnum key is shorter than the record's (120 chars)
        att = REPORT_OK + ATT_TABLE.replace(ROW, self.LONGROW)
        row = f"| {self.LONGROW} | PASS | by hand (adjutant): ok |\n"
        self.branch_work(report=att, verify=self.rec_body(row))
        git(self.wt, "merge", "-q", "--no-edit", "main")
        r = self.go(**self.refused(self.LONGROW, status="FAIL"))
        self.assertEqual(r.returncode, 1); self.assertIn("stored PASS row is FAIL in merge's fresh verify run", r.stderr); self.assertFalse(self.merged())

    # ---- R4 #29c: two claims that collapse to one fresh-run key (first 50 alphanumerics of claim[:70]) would let a later PASS hide an earlier FAIL ----------------
    SAME50_A = "the persistent volume claim for the media library is bound and healthy on nas3 - read"
    SAME50_B = "the persistent volume claim for the media library is bound and healthy on nas3 - write"

    def test_two_claims_sharing_the_fresh_key_refuse_the_merge_naming_both(self):
        self.branch_work(verify=self.rec_body(f"| {self.SAME50_A} | PASS | x |\n| {self.SAME50_B} | PASS | x |\n"))
        git(self.wt, "merge", "-q", "--no-edit", "main")
        r = self.go(STUB_EXTRA_ROWS=f"FAIL\t{self.SAME50_A}\nPASS\t{self.SAME50_B}")        # the FAIL comes first, the PASS after it: collapsed, the PASS would have won
        self.assertEqual(r.returncode, 1); self.assertFalse(self.merged())
        self.assertIn("share one fresh-run key", r.stderr)
        self.assertIn(f"'{self.SAME50_A}'", r.stderr); self.assertIn(f"'{self.SAME50_B}'", r.stderr)    # ... naming BOTH claims, in full (stdout only carries 70 characters of each)

    def test_claims_that_differ_inside_the_first_fifty_alphanumerics_are_fine(self):
        self.branch_work(verify=self.rec_body(f"| first claim about the read path of the volume | PASS | x |\n| second claim about the write path of the volume | PASS | x |\n"))
        git(self.wt, "merge", "-q", "--no-edit", "main")
        r = self.go(STUB_EXTRA_ROWS="PASS\tfirst claim about the read path of the volume\nPASS\tsecond claim about the write path of the volume")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())

    # ---- R3 #20: the rebase path's line is written after the fast-forward, not before the checks ----------------------------------------------------------
    def test_rebase_path_line_is_not_written_when_a_later_check_refuses(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND), reviews={})        # rebase gate accepts the attended row; the required security review is missing
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW))
        self.assertIn("accepted from main:", r.stdout)                                           # the gate DID accept ...
        self.assertEqual(r.returncode, 1); self.assertIn("required review security", r.stderr)    # ... a later check refused
        self.assertFalse(self.merged()); self.assertFalse(log.exists())                          # ... and no line was left behind, so a retry cannot duplicate one

    def test_a_retry_after_a_refused_merge_writes_exactly_one_line(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND), reviews={})
        stub, log = self.drift_stub()
        self.assertEqual(self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW)).returncode, 1)
        self.assertFalse(log.exists())
        self.reset_branch()                                       # the security review is obtained (branch_work writes it) and the merge is retried
        r, log2 = self.attended_case(self.BYHAND)                 # (same log file: it must hold exactly ONE line in total)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(log2, log); self.assertEqual(len(log.read_text().splitlines()), 1)

    def test_waive_flag_still_denied_to_the_coordinator_with_a_waiver_on_main(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND))
        r = self.merge("--waive", "x", "--handoff", "agents/state/handoffs/h.md", role="coordinator", **self.refused(ROW))
        self.assertEqual(r.returncode, 1); self.assertIn("denied to the coordinator", r.stderr)

    def not_behind(self, waiver_ts=None, rows=None, status="FAIL", claims=(ROW2,), **kw):
        # the branch is NOT behind main (main merged into it): no post-rebase re-verify; a stored FAIL row alone stops the green check, a valid waiver line lets it through
        body = rows if rows is not None else f"| {ROW2} | FAIL | expected 1 active, got 0 |\n\n" + self.waiver(t=waiver_ts)
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(body))
        git(self.wt, "merge", "-q", "--no-edit", "main")
        stub, log = self.drift_stub()
        return self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(*claims, status=status), **kw), log

    def test_waiver_on_a_stored_row_in_the_green_check_without_a_rebase(self):
        r, _ = self.not_behind()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertNotIn("rebased", r.stdout); self.assertIn("waived by the adjutant on main", r.stderr)

    def test_stale_waiver_on_a_stored_row_in_the_green_check_refused(self):
        r, log = self.not_behind(self.ts(30))
        self.assertEqual(r.returncode, 1); self.assertIn("verify row not PASS (FAIL)", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    # ---- R2 (security finding 2): the green check writes ONE waived-verify line whenever it rests on a waiver or a row it could not re-run, rebase or not ----
    def test_green_check_waiver_without_a_rebase_writes_one_drift_line(self):
        r, log = self.not_behind()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertNotIn("rebased", r.stdout)
        (line,) = log.read_text().splitlines()
        self.assertTrue(line.startswith(f"waived-verify {ID} merge's green check accepted 0 attended row(s) and 1 waiver(s) from main's record for {STEM} without a re-run; waived: {ROW2} \u2014 "), line)
        self.assertIn("expectation is stale: the Job completed \u2014 adjutant ", line)

    def test_green_check_attended_row_without_a_rebase_writes_one_drift_line(self):
        r, log = self.not_behind(rows=self.BYHAND, status="REFUSED", claims=(ROW,))        # stored PASS by hand, merge's own run says REFUSED, no rebase
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertNotIn("rebased", r.stdout)
        self.assertEqual(log.read_text().splitlines(), [f"waived-verify {ID} merge's green check accepted 1 attended row(s) from main's record for {STEM} without a re-run; attended: {ROW}"])

    def test_green_check_writes_nothing_when_no_row_rests_on_main_alone(self):
        self.branch_work(verify=self.rec_body(""))          # every stored row (just `c`) is one merge's own fresh run re-ran and PASSed
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(log.exists())

    def test_green_check_line_is_not_written_when_the_merge_is_refused(self):
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(self.BYHAND), reviews={})        # the required security review is missing
        git(self.wt, "merge", "-q", "--no-edit", "main")
        stub, log = self.drift_stub()
        r = self.go(MERGE_DRIFT_BIN=str(stub), **self.refused(ROW))
        self.assertEqual(r.returncode, 1); self.assertIn("required review security", r.stderr); self.assertFalse(self.merged()); self.assertFalse(log.exists())

    def test_rebase_path_stays_one_line_and_the_green_check_adds_only_what_the_rebase_line_lacks(self):
        # attended row accepted by the rebase gate AND passed again by the green check: ONE line (the rebase gate's), no second one
        r, log = self.attended_case(self.BYHAND)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(len(log.read_text().splitlines()), 1)

    def test_rebase_path_waiver_the_rebase_gate_did_not_use_still_gets_a_green_check_line(self):
        # stored FAIL row with a waiver, but merge's re-verify run no longer has that row failing (it passes): the rebase gate accepts nothing, the green check waives
        stub, log = self.drift_stub()
        self.branch_work(report=REPORT_ATT, verify=self.rec_body(f"| {ROW2} | FAIL | expected 1 active, got 0 |\n\n" + self.waiver()))
        r = self.go(MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertIn("rebased", r.stdout)
        (line,) = log.read_text().splitlines()
        self.assertIn("merge's green check accepted 0 attended row(s) and 1 waiver(s)", line)

class BehindMain(Base):
    def advance_main(self, rel="other.txt", text="main moved\n"):
        self.write(self.repo, rel, text); self.commit(self.repo, "main moves")

    def test_clean_rebase_reverifies_then_merges(self):
        self.branch_work()
        self.advance_main()
        r = self.merge()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("rebased init/", r.stdout); self.assertIn("re-verify after rebase: 1 PASS", r.stdout)
        self.assertEqual((self.repo / "other.txt").read_text(), "main moved\n")
        self.assertEqual((self.repo / "code.txt").read_text(), "changed\n")
        self.assertTrue(self.merged())
        self.assertEqual(git(self.repo, "status", "--porcelain").stdout.strip(), "")   # no stray verify record left in main's tree

    def test_rebase_then_failing_reverify_refuses_and_leaves_main_clean(self):
        self.branch_work()
        self.advance_main()
        r = self.merge(STUB_VERIFY="fail")
        self.assertEqual(r.returncode, 1); self.assertIn("verify no longer passes", r.stderr); self.assertFalse(self.merged())
        self.assertEqual(git(self.repo, "status", "--porcelain").stdout.strip(), "")

    def drift_stub(self):
        log = self.tmp / "drift.out"
        stub = self.tmp / "drift"
        stub.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "' + str(log) + '"\n'); stub.chmod(0o755)
        return stub, log

    def test_waive_over_failing_reverify_writes_the_drift_line(self):   # 2026-10-26: this branch merged silently
        self.branch_work()
        self.advance_main()
        stub, log = self.drift_stub()
        r = self.merge("--waive", "known shape FAIL", STUB_VERIFY="fail", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertTrue(self.merged())
        self.assertIn("WAIVED verify for", r.stdout); self.assertIn("known shape FAIL", r.stdout)
        lines = log.read_text().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(f"waived-verify {ID} merge over a verifier table with failures (0 PASS / 1 FAIL / 0 CHECK-REFUSED-SKIP; verify exit 0): known shape FAIL", lines[0])

    def test_waive_over_passing_reverify_writes_no_drift_line(self):
        self.branch_work()
        self.advance_main()
        stub, log = self.drift_stub()
        r = self.merge("--waive", "unneeded", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertNotIn("WAIVED", r.stdout)
        self.assertFalse(log.exists())

    def test_unroled_caller_gets_no_acceptance_from_main(self):   # review 13: the attended-record path is the coordinator's alone
        self.branch_work(report=REPORT_ATT, vrec=False)
        self.write(self.repo, VREC, self.vtext(f"# Verifier record \u2014 {STEM} \u2014 {self.ts(1)}\n| Claim | Result | Actual |\n|---|---|---|\n| c | PASS | x |\n"
                                                f"| {ROW} | PASS | by hand (adjutant): ok |\n"))
        self.commit(self.repo, "attended record on main")                      # (main moved: the rebase path runs)
        stub, log = self.drift_stub()
        r = self.merge(MERGE_DRIFT_BIN=str(stub), STUB_EXTRA_ROWS=f"REFUSED\t{ROW}")
        self.assertEqual(r.returncode, 1); self.assertIn("verify no longer passes", r.stderr); self.assertNotIn("accepted from main", r.stdout + r.stderr)
        self.assertFalse(self.merged()); self.assertFalse(log.exists())
        self.assertEqual(git(self.repo, "status", "--porcelain").stdout.strip(), "")

    def test_unroled_waive_over_refused_rows_is_the_old_waiver_line_only(self):
        self.branch_work()
        self.advance_main()
        stub, log = self.drift_stub()
        r = self.merge("--waive", "adjutant reviewed", MERGE_DRIFT_BIN=str(stub), STUB_EXTRA_ROWS=f"REFUSED\t{ROW}")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertTrue(self.merged())
        (line,) = log.read_text().splitlines()
        self.assertIn("merge over a verifier table with failures (1 PASS / 0 FAIL / 1 CHECK-REFUSED-SKIP; verify exit 0): adjutant reviewed", line)
        self.assertNotIn("attended", line)

    def test_waive_drift_lines_are_written_after_the_fast_forward(self):   # R4: not before the checks - a merge that stops later must leave none
        self.branch_work()
        self.advance_main()
        log = self.tmp / "order.out"
        stub = self.tmp / "drift-order"
        stub.write_text(f'#!/usr/bin/env bash\nif git -C "{self.repo}" merge-base --is-ancestor "init/$2" main 2>/dev/null; then echo "merged: $3" >> "{log}"; else echo "NOT-YET: $3" >> "{log}"; fi\n'); stub.chmod(0o755)
        r = self.merge("--waive", "known shape FAIL", STUB_VERIFY="fail", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout); self.assertIn("WAIVED verify for", r.stdout)
        (line,) = log.read_text().splitlines()
        self.assertTrue(line.startswith("merged: merge over a verifier table with failures"), line)       # init/<id> was already part of main when the line was written

    def test_no_table_waive_line_is_also_written_after_the_fast_forward(self):
        self.write(self.wt, "code.txt", "changed\n"); self.commit(self.wt, "code")
        self.write(self.wt, REPORT, REPORT_OK); self.commit(self.wt, "report")                                # no verify record at all
        log = self.tmp / "order2.out"
        stub = self.tmp / "drift-order2"
        stub.write_text(f'#!/usr/bin/env bash\nif git -C "{self.repo}" merge-base --is-ancestor "init/$2" main 2>/dev/null; then echo "merged: $3" >> "{log}"; else echo "NOT-YET: $3" >> "{log}"; fi\n'); stub.chmod(0o755)
        r = self.merge("--waive", "test", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr); (line,) = log.read_text().splitlines()
        self.assertEqual(line, "merged: merge without a saved verifier table: test")

    def test_conflicting_rebase_aborts_and_goes_up(self):
        self.branch_work()
        self.advance_main("code.txt", "main edit of the same file\n")
        before = git(self.wt, "rev-parse", "HEAD").stdout
        r = self.merge()
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr); self.assertIn("conflicts", r.stderr)
        self.assertEqual(git(self.wt, "rev-parse", "HEAD").stdout, before)               # branch untouched
        self.assertEqual(git(self.wt, "status", "--porcelain").stdout.strip(), "")        # no rebase left in progress
        self.assertFalse(self.merged())

    def test_not_behind_skips_rebase(self):
        self.branch_work()
        r = self.merge()
        self.assertEqual(r.returncode, 0); self.assertNotIn("rebased", r.stdout)


def load_lib():
    path = Path(__file__).resolve().parents[3] / "agents/lib/merge_attended.py"
    loader = SourceFileLoader("merge_attended_under_test", str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(mod)
    return mod


class FvGate(Base):
    """80-fv-merge-gate: `eval tla` / the guard-oracle regression run before the fast-forward, for every caller. The checkers are stubs
    (MERGE_FV_TLA_BIN / MERGE_FV_ORACLE_BIN) that log each call; one test runs the real TLC on a fixture branch that breaks S5."""
    def stubs(self, tla_rc=0, tla_out="PASS main Dispatch.cfg\n", orc_rc=0, orc_out="fv: oracle PASS 0 new / 2 fixed\n"):
        self.calls = self.tmp / "fv.calls"
        for name, rc, out in (("tla", tla_rc, tla_out), ("orc", orc_rc, orc_out)):
            f = self.tmp / f"fv-{name}"
            f.write_text(f"#!/usr/bin/env bash\necho \"{name} $PWD $*\" >> {self.calls}\nprintf '%b' {json.dumps(out)}\nexit {rc}\n"); f.chmod(0o755)
        self.fvenv = {"MERGE_FV_TLA_BIN": str(self.tmp / "fv-tla"), "MERGE_FV_ORACLE_BIN": str(self.tmp / "fv-orc")}

    def ran(self):
        return self.calls.read_text() if self.calls.exists() else ""

    def run_merge(self, *args, **kw):
        return self.merge(*args, **{**self.fvenv, **kw})

    def test_tla_trigger_runs_tla_only_and_prints_the_honest_line(self):
        self.stubs(); self.branch_work({"agents/bin/dispatch": "x\n"})
        r = self.run_merge("--f-path-ok", "t")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged())
        self.assertIn("fv: tla PASS (model; code cites unverified) 1 configs", r.stdout)
        self.assertIn("tla", self.ran()); self.assertNotIn("orc", self.ran())

    def test_tla_failure_refuses(self):
        self.stubs(tla_rc=1, tla_out="FAIL main Dispatch.cfg rc=12 Invariant S5 is violated.\n"); self.branch_work({"agents/prompts/sweep.md": "x\n"})
        r = self.run_merge("--f-path-ok", "t")
        self.assertEqual(r.returncode, 1); self.assertIn("fv: tla fail", r.stderr); self.assertIn("S5", r.stderr); self.assertFalse(self.merged())

    def test_oracle_trigger_runs_oracle_only_and_new_violation_refuses(self):
        self.stubs(); self.branch_work({"agents/hooks/guard.sh": "x\n"})
        r = self.run_merge("--f-path-ok", "t")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("fv: oracle PASS 0 new / 2 fixed", r.stdout)
        self.assertIn("orc", self.ran()); self.assertNotIn("tla", self.ran())

    def test_oracle_new_violation_refuses(self):
        self.stubs(orc_rc=1, orc_out="NEW: worker write-outside-scope|x\nfv: oracle FAIL 1 new / 0 fixed\n"); self.branch_work({"agents/fv/oracle.py": "x\n"})
        r = self.run_merge()
        self.assertEqual(r.returncode, 1); self.assertIn("fv: oracle fail", r.stderr); self.assertIn("NEW: worker", r.stderr); self.assertFalse(self.merged())

    def test_neither_path_runs_neither_check(self):
        self.stubs(tla_rc=1, orc_rc=1); self.branch_work({"code.txt": "x\n", "agents/fv/README.md": "doc\n", "agents/bin/note-to-overmind": "x\n"})
        r = self.run_merge("--f-path-ok", "t")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(self.ran(), ""); self.assertNotIn("fv:", r.stdout)

    def test_a_branch_cannot_shrink_its_own_trigger_list(self):
        self.stubs(tla_rc=1, tla_out="FAIL\n"); self.branch_work({"agents/fv/triggers.txt": "# emptied\n"})
        r = self.run_merge()
        self.assertEqual(r.returncode, 1); self.assertIn("fv: tla fail", r.stderr)

    def test_unavailable_refuses_distinctly_with_the_waive_command(self):
        self.stubs(orc_rc=3, orc_out="fv: oracle UNAVAILABLE: sandbox pod could not be brought up\n"); self.branch_work({"agents/hooks/guard.sh": "x\n"})
        r = self.run_merge("--f-path-ok", "t")
        self.assertEqual(r.returncode, 1); self.assertIn("fv: oracle unavail", r.stderr); self.assertIn("sandbox pod", r.stderr)
        self.assertIn(f'agents/bin/merge {ID} --waive-fv', r.stderr); self.assertFalse(self.merged())

    def test_timeout_is_unavailable_not_a_pass(self):
        self.stubs(); (self.tmp / "fv-tla").write_text("#!/usr/bin/env bash\nsleep 5\n"); self.branch_work({"agents/bin/row": "x\n"})
        r = self.run_merge("--f-path-ok", "t", MERGE_FV_TIMEOUT="1")
        self.assertEqual(r.returncode, 1); self.assertIn("timed out", r.stderr); self.assertIn("--waive-fv", r.stderr)

    def test_waive_fv_merges_and_writes_one_drift_line(self):
        stub, log = self.drift_stub()
        self.stubs(tla_rc=1, tla_out="FAIL main Dispatch.cfg\n"); self.branch_work({"agents/bin/row": "x\n"})
        r = self.run_merge("--f-path-ok", "t", "--waive-fv", "model is stale, fix in the next brief", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(self.merged()); self.assertIn("fv: tla WAIVED", r.stdout)
        lines = [l for l in log.read_text().splitlines() if l.startswith("waived-fv ")]
        self.assertEqual(len(lines), 1, log.read_text()); self.assertIn("model is stale", lines[0]); self.assertIn(ID, lines[0])

    def test_waive_fv_without_a_trigger_writes_no_drift(self):
        stub, log = self.drift_stub(); self.stubs(); self.branch_work()
        r = self.run_merge("--waive-fv", "why", MERGE_DRIFT_BIN=str(stub))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertFalse(log.exists())

    def test_coordinator_cannot_waive_fv(self):
        self.stubs(); self.branch_work()
        r = self.run_merge("--handoff", "agents/state/handoffs/h.md", "--waive-fv", "why", role="coordinator")
        self.assertEqual(r.returncode, 1); self.assertIn("--waive-fv is denied to the coordinator", r.stderr); self.assertFalse(self.merged())

    def test_coordinator_failure_goes_up(self):
        self.stubs(tla_rc=2, tla_out="eval tla: toolchain missing\n"); self.branch_work({"agents/fv/Stars.tla": "x\n"})
        r = self.run_merge("--handoff", "agents/state/handoffs/h.md", role="coordinator")
        self.assertEqual(r.returncode, 1); self.assertIn("goes up", r.stderr)   # (class-F or fv: either way the coordinator never merges it)

    @unittest.skipUnless((Path.home() / "opt/tla/tla2tools.jar").exists(), "no TLC toolchain")
    def test_real_tlc_branch_that_breaks_s5_is_refused(self):
        src = MERGE.parents[2]
        fvdir = self.repo / "agents/fv"; shutil.copytree(src / "agents/fv", fvdir, ignore=shutil.ignore_patterns("findings", "sandbox", "__pycache__"))
        self.write(self.repo, "agents/bin/eval", (src / "agents/bin/eval").read_text()); (self.repo / "agents/bin/eval").chmod(0o755)
        self.write(self.repo, "agents/lib/inbox.py", (src / "agents/lib/inbox.py").read_text())   # eval imports it from ../lib
        self.commit(self.repo, "fv fixture")
        git(self.repo, "worktree", "remove", "--force", str(self.wt)); git(self.repo, "branch", "-D", f"init/{ID}")
        git(self.repo, "worktree", "add", "-q", "-b", f"init/{ID}", str(self.wt), "main")
        cfg = (fvdir / "Dispatch.cfg").read_text().replace("MUT_NoPidCheck = FALSE", "MUT_NoPidCheck = TRUE")   # drops dispatch's pid check -> two live overseers
        wrapper = self.tmp / "tla-one"; wrapper.write_text(f'#!/usr/bin/env bash\nexec "{self.wt}/agents/bin/eval" tla Dispatch.cfg\n'); wrapper.chmod(0o755)
        self.branch_work({"agents/fv/Dispatch.cfg": cfg})
        r = self.merge("--f-path-ok", "t", MERGE_FV_TLA_BIN=str(wrapper), MERGE_FV_TIMEOUT="300")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("fv: tla fail", r.stderr); self.assertIn("FAIL main", r.stderr); self.assertIn("Invariant S5 is violated", r.stderr); self.assertFalse(self.merged())


class AttendedLib(unittest.TestCase):
    """agents/lib/merge_attended.py on its own: stamps, attribution, waivers, binding, the CLI. `now` is real; stamps are built relative to it."""
    ma = load_lib()
    NOW = datetime.datetime.now().astimezone()

    def ts(self, hours_ago=0.0, tz=True):
        t = self.NOW - datetime.timedelta(hours=hours_ago)
        return t.isoformat(timespec="seconds") if tz else t.replace(tzinfo=None).isoformat(timespec="seconds")

    def rec(self, rows="", title_hours=1.0, extra=""):
        return f"# Verifier record — s — {self.ts(title_hours, tz=False)}\n{extra}| Claim | Result | Actual |\n|---|---|---|\n{rows}"

    def stamp(self, actual, **kw):
        rec = self.ma.header(self.rec(**kw))
        return self.ma.attended_stamp(actual, rec, self.NOW)[0]

    def test_by_hand_dated_by_the_title_stamp(self):
        self.assertIsNotNone(self.stamp("by hand (adjutant): ok"))
        self.assertIsNone(self.stamp("by hand (adjutant): ok", title_hours=24.5))
        self.assertIsNone(self.stamp("by hand: ok", title_hours=-3))                     # 3 h in the future
        self.assertIsNotNone(self.stamp("by hand: ok", title_hours=-0.05))              # 3 min of clock skew is fine

    def test_marker_must_start_the_cell_and_a_machine_cell_is_not_attribution(self):
        self.assertIsNone(self.stamp("kubectl said it was done by hand"))
        self.assertIsNone(self.stamp("Read-only file system"))
        self.assertIsNotNone(self.stamp("By the adjutant: read it"))

    def test_row_own_as_of_stamp_wins_either_way(self):
        self.assertIsNotNone(self.stamp(f"by hand as of {self.ts(2)}", title_hours=60))
        self.assertIsNone(self.stamp(f"by hand as of {self.ts(30)}", title_hours=1))
        self.assertIsNone(self.stamp("by hand as of 2026-13-45T99:99", title_hours=1))   # unparseable: fail closed

    def test_caller_header_roles(self):
        for role, ok in (("adjutant", True), ("interactive", True), ("coordinator", False), ("strategist", False), ("overmind", False), ("unknown", False)):
            with self.subTest(role=role):
                got = self.stamp("PASS output", extra=f"caller: {role} · {self.ts(2)}\n")
                self.assertEqual(got is not None, ok)
        self.assertIsNone(self.stamp("out", extra=f"caller: adjutant · {self.ts(25)}\n"))
        self.assertIsNone(self.stamp("out", extra="caller: adjutant\n"))                  # a role with no stamp proves nothing about when

    def test_resolved_by_the_adjutant_line(self):
        self.assertIsNotNone(self.stamp("out", extra="Rows resolved by the adjutant today.\n"))
        self.assertIsNone(self.stamp("out", extra="Rows resolved by the coordinator from the adjutant's reads.\n"))
        self.assertIsNone(self.stamp("out", extra=f"Rows resolved by the adjutant at {self.ts(30)}.\n", title_hours=1.0))      # the line's own (old) stamp wins over a fresh title
        self.assertIsNotNone(self.stamp("out", extra=f"Rows resolved by the adjutant at {self.ts(2)}.\n", title_hours=40))
        self.assertIsNone(self.stamp("out", extra="waiver: x — resolved by the adjutant — adjutant 2020-01-01T00:00:00\n", title_hours=30))

    def waivers(self, text):
        return self.ma.waivers(text, self.NOW)

    def test_waiver_lines(self):
        t = self.ts(1, tz=False)
        self.assertEqual(len(self.waivers(f"waiver: a claim — stale — adjutant {t}\n- waiver: b – r2 – adjutant {t}\nwaiver: c -- r3 -- adjutant {t}\nwaiver: d - r4 - Adjutant {t}\n")), 4)
        for bad in (f"waiver: a — r — coordinator {t}", f"waiver: a — r — adjutant {self.ts(25, tz=False)}", "waiver: a — r — adjutant",
                    f"waiver a — r — adjutant {t}", f"waiver: a — r — adjutant {self.ts(-3, tz=False)}", f"| waiver: a — r — adjutant {t} |"):
            with self.subTest(bad=bad):
                self.assertEqual(self.waivers(bad + "\n"), [], bad)

    def test_waiver_re_is_a_named_module_constant_with_the_agreed_shape(self):   # R2: the role guard imports or mirrors it - its text must not drift
        self.assertTrue(hasattr(self.ma, "WAIVER_RE"))
        expect = (r"^\s*(?:[-*>]\s*)?waiver:\s*(.+?)\s+(?:" + "\u2014|\u2013" + r"|--|-)\s+adjutant\s+(%s)\s*$") % self.ma.ISO
        self.assertEqual(self.ma.WAIVER_RE.pattern, expect)
        self.assertEqual(self.ma.WAIVER_RE.flags & re.I, re.I)
        m = self.ma.WAIVER_RE.match(f"- Waiver: a claim \u2014 the reason \u2014 Adjutant {self.ts(1, tz=False)}")
        self.assertEqual(m.group(1), "a claim \u2014 the reason"); self.assertEqual(self.ma.parse_ts(m.group(2)).tzinfo is not None, True)
        self.assertIsNone(self.ma.WAIVER_RE.match("waiver: a \u2014 r \u2014 coordinator 2026-10-28T20:00:00"))

    def test_waived_detail_carries_the_stamp_and_reason_and_green_drift_text_names_them(self):
        t = self.ts(1, tz=False)
        text = self.rec("| a | FAIL | x |\n") + f"waiver: a \u2014 stale expectation \u2014 adjutant {t}\n"
        d = self.ma.waived_detail(text, self.NOW)
        self.assertEqual(list(d), ["a"]); (stamp, reason), = d["a"]; self.assertEqual(reason, "stale expectation")
        line = self.ma.green_drift_text("s", ["by hand claim"], [("a", stamp, reason)])
        self.assertTrue(line.startswith("merge's green check accepted 1 attended row(s) and 1 waiver(s) from main's record for s without a re-run; attended: by hand claim; waived: a \u2014 stale expectation \u2014 adjutant "), line)
        self.assertEqual(self.ma.green_drift_text("s", ["x"], []), "merge's green check accepted 1 attended row(s) from main's record for s without a re-run; attended: x")

    def test_a_neutralised_claim_still_meets_its_original(self):   # R4 #29a: a roled record writes `by·hand` for `by hand`; claim matching must not care
        self.assertEqual(self.ma.norm("checked by\u00b7hand last week"), self.ma.norm("checked by hand last week"))
        main = self.rec("| checked by hand last week | PASS | by hand (adjutant): ok |\n")
        rep = "## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n| checked by hand last week | `kubectl a` | ~x |\n"
        v = self.decide([("checked by\u00b7hand last week", "REFUSED", "")], main, report_ref=rep, report_now=rep)
        self.assertEqual([x["kind"] for x in v], ["attended"])

    def test_waiver_reason_split_handles_dashes_in_the_claim_and_needs_a_reason(self):
        k = self.ma.norm("deploy carries the volume - romm-library-psx")
        self.assertEqual(self.ma.waiver_reason("deploy carries the volume - romm-library-psx - stale expectation", k), "stale expectation")
        self.assertIsNone(self.ma.waiver_reason("deploy carries the volume - romm-library-psx", k))
        self.assertIsNone(self.ma.waiver_reason("deploy carries the volume - romm-library-psx - x", k))     # reason under 3 chars
        self.assertIsNone(self.ma.waiver_reason("deploy carries - stale expectation", k))

    def test_waived_counts_skip_rows_never(self):
        t = self.ts(1, tz=False)
        text = self.rec("| a | FAIL | x |\n| b | SKIP | y |\n| c | PASS | z |\n") + f"waiver: a — old — adjutant {t}\nwaiver: b — old — adjutant {t}\n"
        self.assertEqual(self.ma.waived_counts(text, self.NOW), {"a": 1})

    REPORT = "## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n| r1 | `kubectl a` | ~x |\n| r1 | `kubectl b` | ~y |\n| r2 | `kubectl c` | ~z |\n"

    def decide(self, fresh, main, report_ref=None, report_now=None):
        return self.ma.decide(fresh, main, self.NOW, report_now or self.REPORT, self.REPORT if report_ref is None else report_ref)

    def test_duplicate_claims_pair_by_position(self):
        main = self.rec("| r1 | PASS | by hand: first |\n| r1 | FAIL | by hand: second |\n| r2 | PASS | by hand: ok |\n")
        v = self.decide([("r1", "REFUSED", ""), ("r1", "REFUSED", ""), ("r2", "REFUSED", "")], main)
        self.assertEqual([x["kind"] for x in v], ["attended", None, "attended"])
        self.assertIn("not PASS", v[1]["detail"])

    def test_pass_rows_are_not_decided_and_no_reference_report_keeps_everything(self):
        main = self.rec("| r2 | PASS | by hand: ok |\n")
        self.assertEqual(self.decide([("r2", "PASS", "")], main), [])
        v = self.decide([("r2", "REFUSED", "")], main, report_ref="")
        self.assertEqual(v[0]["kind"], None); self.assertIn("no copy of the report", v[0]["detail"])

    def test_changed_report_row_keeps_it_but_an_unchanged_one_beside_it_is_accepted(self):
        main = self.rec("| r1 | PASS | by hand: a |\n| r1 | PASS | by hand: b |\n| r2 | PASS | by hand: c |\n")
        now = self.REPORT.replace("`kubectl c` | ~z", "`kubectl c --changed` | ~z")
        v = self.decide([("r1", "REFUSED", ""), ("r1", "REFUSED", ""), ("r2", "REFUSED", "")], main, report_now=now)
        self.assertEqual([x["kind"] for x in v], ["attended", "attended", None]); self.assertIn("changed since", v[2]["detail"])

    def test_a_claim_missing_from_the_report_is_kept(self):
        main = self.rec("| ghost | PASS | by hand: ok |\n")
        v = self.decide([("ghost", "REFUSED", "")], main)
        self.assertEqual(v[0]["kind"], None)

    def test_only_waivable_statuses_and_one_line_per_row(self):
        t = self.ts(1, tz=False)
        main = self.rec("| r2 | FAIL | x |\n") + f"waiver: r2 — stale expectation — adjutant {t}\n"
        for st, kind in (("FAIL", "waiver"), ("CHECK", "waiver"), ("REFUSED", "waiver"), ("SKIP", None)):
            self.assertEqual(self.decide([("r2", st, "")], main)[0]["kind"], kind, st)
        v = self.decide([("r2", "FAIL", ""), ("r2", "FAIL", "")], main)         # one line covers one row
        self.assertEqual([x["kind"] for x in v], ["waiver", None])

    def test_rewrite_turns_accepted_rows_into_pass_rows_with_their_source(self):
        fresh = "# Verifier record — s — 2026-10-28T20:00:00\ncommit: " + "a" * 40 + "\n| Claim | Result | Actual output (trimmed) |\n|---|---|---|\n| r1 | PASS | ok |\n| r2 | REFUSED | no |\n| r1 | FAIL | bad |\n"
        v = [{"i": 1, "status": "REFUSED", "claim": "r2", "kind": "attended", "stamp": self.NOW, "detail": "by hand: ok | pipe"},
             {"i": 2, "status": "FAIL", "claim": "r1", "kind": None, "stamp": None, "detail": "kept"}]
        out = self.ma.rewrite(fresh, v, self.NOW)
        self.assertIn("| r2 | PASS | accepted from main (attended, ", out); self.assertIn("by hand: ok / pipe", out)
        self.assertIn("| r1 | FAIL | bad |", out); self.assertIn("| r1 | PASS | ok |", out)
        self.assertEqual(out.splitlines()[1], "accepted from main: 1 attended row(s), 0 waiver(s) (merge %s)" % self.NOW.isoformat(timespec="seconds"))
        self.assertIn("commit: " + "a" * 40, out)

    def test_cli_accept_json_and_disagreeing_inputs(self):
        d = Path(tempfile.mkdtemp(prefix="ma-cli-"))
        try:
            (d / "fresh").write_text("| Claim | Result | Actual |\n|---|---|---|\n| r1 | PASS | ok |\n| r2 | REFUSED | no |\n")
            (d / "out").write_text("PASS     r1\nREFUSED  r2\n-> x\n")
            (d / "main").write_text(self.rec("| r2 | PASS | by hand: ok |\n"))
            (d / "rep").write_text(self.REPORT)
            argv = [sys.executable, "-I", str(Path(self.ma.__file__)), "accept", "--stem", "s", "--fresh", str(d / "fresh"), "--fresh-out", str(d / "out"),
                    "--main", str(d / "main"), "--report-now", str(d / "rep"), "--report-ref", str(d / "rep"), "--rewrite", str(d / "rew")]
            r = subprocess.run(argv, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            j = json.loads(r.stdout)
            self.assertEqual([a["claim"] for a in j["accepted"]], ["r2"]); self.assertEqual(j["accepted"][0]["label"], "attended")
            self.assertEqual(j["kept"], []); self.assertEqual(j["drift"], "merge accepted 1 attended row(s) from main for s")
            self.assertIn("| r2 | PASS | accepted from main (attended", (d / "rew").read_text())
            (d / "out").write_text("PASS     r1\nPASS     r2\n")                         # verify said PASS, its record says REFUSED
            r = subprocess.run(argv, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (3, ""))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_lib_has_no_env_or_argument_that_moves_now_or_the_window(self):
        src = Path(self.ma.__file__).read_text()
        self.assertNotIn("environ", src); self.assertNotIn("--now", src)


if __name__ == "__main__":
    unittest.main()
