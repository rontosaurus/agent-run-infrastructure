"""Role guard (80-coordinator-live §4): the gate cases, role.sh and handoff.py on fixtures.
   python3 -m unittest agents/tests/coordinator/test_role_guard.py"""
import json, os, re, shutil, subprocess, tempfile, time, unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../.."))
EVAL = os.path.join(ROOT, "agents/bin/eval")
ROLE_SH = os.path.join(ROOT, "agents/lib/role.sh")
HANDOFF = os.path.join(ROOT, "agents/lib/handoff.py")
HOOK = os.path.join(ROOT, "agents/hooks/role-guard.py")
OPEN = "---\nid: demo\ntopic: x demo\nstatus: open\nfrom: adj-1\n---\n## What\nx\n"


def load_guard(repo):   # a fresh copy of the hook bound to another AGENTS_REPO (RP is read at import)
    import importlib.util
    old = os.environ.get("AGENTS_REPO"); os.environ["AGENTS_REPO"] = repo
    try:
        spec = importlib.util.spec_from_file_location("rg_" + str(abs(hash(repo))), HOOK); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m
    finally:
        if old is None: os.environ.pop("AGENTS_REPO", None)
        else: os.environ["AGENTS_REPO"] = old


def git(repo, *a):
    subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="rg-test-")
        self.sess = os.path.join(self.repo, "agents/state/sessions")
        os.makedirs(self.sess)
        self.rstate = self.repo + "-rgstate"; self.roles = os.path.join(self.rstate, "roles")   # role files live outside the repo (2026-10-26)
        os.makedirs(self.roles)
        os.makedirs(os.path.join(self.repo, "agents/state/handoffs"))
        git(self.repo, "init", "-q", "-b", "main")
        self.env = dict(os.environ, AGENTS_REPO=self.repo, AGENT_EVAL="1", ROLE_GUARD_STATE=self.rstate)
        self.env.pop("AGENT_ROLE", None)
        self.clisess = self.repo + "-clisessions"; os.makedirs(self.clisess)   # ~/.claude/sessions stand-in: empty unless a test fills it (the real one names THIS test run's own CLI)
        self.env["CLAUDE_SESSIONS_DIR"] = self.clisess; self.env["AGENTS_TEST"] = "1"; self.env["ROLE_TICKET_WAIT"] = "1"   # overrides are honoured only under the test flag

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True); shutil.rmtree(self.rstate, ignore_errors=True); shutil.rmtree(self.clisess, ignore_errors=True)

    def put(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)

    def commit(self, subject="f", *paths):
        git(self.repo, "add", *(paths or ("-A",)))
        git(self.repo, "commit", "-q", "--allow-empty", "-m", subject)

    def agents(self, rows):
        p = os.path.join(self.repo, "agents.json")
        open(p, "w").write(json.dumps(rows))
        self.env["HANDOFF_AGENTS_JSON"] = p


class RoleGates(unittest.TestCase):
    def test_all_cases_match(self):
        r = subprocess.run([EVAL, "role-gates"], capture_output=True, text=True, env=dict(os.environ, EVAL_REPO=ROOT))
        last = r.stdout.strip().splitlines()[-1]
        n, m = last.split()[0].split("/")
        self.assertEqual((r.returncode, n), (0, m), r.stdout[-2000:])
        self.assertGreaterEqual(int(m), 45)

    def test_hook_is_small_and_compiles(self):
        self.assertLessEqual(len(open(HOOK).read().splitlines()), 1000)   # 2026-12-16: cap 900 -> 1000 (reviewed guard growth, 954 lines); earlier: cap raised 400 -> 550 -> 650 (review-2026-10-25 fixes) -> 720 (read 6: the exact argv table) -> 740 (reads 7-9: resolved credential words) -> 768 (strategist argv shapes, 80-strategist-live B1/N1-N3) -> 790 (reader rule, 80-reader-rule) -> 860 (review 13: connector reply path, star --clear COORD, log-message masking, attended verify-record tokens) -> 900 (R2: owned records, strategist scope, commit-push, id-only recipients)
        subprocess.run(["python3", "-m", "py_compile", HOOK], check=True)

    def test_argv_table_mirrored_and_covered(self):   # read 6 #4: the README carries every shape; every tool has an allow and a deny case
        import importlib.util
        spec = importlib.util.spec_from_file_location("rg", HOOK); rg = importlib.util.module_from_spec(spec); spec.loader.exec_module(rg)
        readme = open(os.path.join(ROOT, "agents/README.md")).read()
        cases = [json.loads(l) for l in open(os.path.join(ROOT, "agents/eval/roles/cases.jsonl")) if l.strip()]
        self.assertNotIn("status-lock", rg.ARGV); self.assertNotIn("handoff", rg.ARGV)
        for k, shapes in rg.ARGV.items():
            for sh in shapes:
                self.assertIn("`" + f"{k} {sh}".strip().replace("|", "\\|") + "`", readme, k)
            got = {c["expect"] for c in cases if c["name"].startswith("r3-coord-") and isinstance(c["payload"], dict)
                   and str(c["payload"].get("tool_input", {}).get("command", "")).split(" ")[0].endswith("/agents/bin/" + k)}
            self.assertTrue({"allow", "deny"} <= got, f"{k}: {got}")


class RoleSh(Fixture):
    def run_sh(self, what, **env):
        e = dict(self.env, **env)
        return subprocess.run([ROLE_SH, what], capture_output=True, text=True, env=e).stdout.strip()

    def test_env_wins(self):
        self.assertEqual(self.run_sh("role", AGENT_ROLE="strategist"), "strategist")

    def test_registry_beats_env_for_coordinator_but_env_stands_otherwise(self):
        open(os.path.join(self.sess, "sid-4.json"), "w").write(json.dumps({"session_id": "sid-4", "pid": os.getpid(), "cwd": "/home/agent/sessions/roles/coordinator"}))
        open(os.path.join(self.roles, "sid-4"), "w").write("coordinator\n")
        self.assertEqual(self.run_sh("role", AGENT_ROLE="worker"), "coordinator")
        open(os.path.join(self.roles, "sid-4"), "w").write("adjutant\n")
        self.assertEqual(self.run_sh("role", AGENT_ROLE="worker"), "coordinator")   # registered from the role folder: that role, whatever the file says (#7)
        open(os.path.join(self.sess, "sid-4.json"), "w").write(json.dumps({"session_id": "sid-4", "pid": os.getpid(), "cwd": "/home/agent/sessions"}))
        self.assertEqual(self.run_sh("role", AGENT_ROLE="worker"), "worker")
        os.remove(os.path.join(self.roles, "sid-4"))
        open(os.path.join(self.sess, "sid-4.json"), "w").write(json.dumps({"session_id": "sid-4", "pid": os.getpid(), "cwd": "/home/agent/sessions/roles/coordinator"}))
        open(os.path.join(self.sess, "star-COORD"), "w").write("desk\t* COORD - d\tsid-4\n")
        self.assertEqual(self.run_sh("role", AGENT_ROLE="worker"), "coordinator")

    def test_default_is_interactive(self):
        self.assertEqual(self.run_sh("role"), "interactive")

    def test_process_tree_resolves_role_file(self):
        # role.sh is a child of this python process, so a registry entry with our pid is its "claude ancestor"
        open(os.path.join(self.sess, f"sid-1.json"), "w").write(json.dumps({"session_id": "sid-1", "pid": os.getpid()}))
        open(os.path.join(self.roles, "sid-1"), "w").write("coordinator\n")
        self.assertEqual(self.run_sh("sid"), "sid-1")
        self.assertEqual(self.run_sh("role"), "coordinator")

    def test_star_coord_third_field(self):
        open(os.path.join(self.sess, "sid-2.json"), "w").write(json.dumps({"session_id": "sid-2", "pid": os.getpid(), "cwd": "/home/agent/sessions/roles/coordinator"}))
        open(os.path.join(self.sess, "star-COORD"), "w").write("desk\t* COORD - 2026-10-25\tsid-2\n")
        self.assertEqual(self.run_sh("role"), "coordinator")

    def test_star_coord_needs_coordinator_folder_registration(self):
        open(os.path.join(self.sess, "sid-2.json"), "w").write(json.dumps({"session_id": "sid-2", "pid": os.getpid(), "cwd": "/home/agent/sessions"}))
        open(os.path.join(self.sess, "star-COORD"), "w").write("desk\t* COORD - 2026-10-25\tsid-2\n")
        self.assertEqual(self.run_sh("role"), "interactive")

    def test_star_bin_writes_caller_sid_and_refuses_without(self):
        star = os.path.join(os.path.dirname(ROLE_SH), "..", "bin", "star")
        r = subprocess.run([star, "COORD", "id1", "* COORD - d"], capture_output=True, text=True, env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.sess, "star-COORD")))
        open(os.path.join(self.sess, "sid-9.json"), "w").write(json.dumps({"session_id": "sid-9", "pid": os.getpid()}))
        r = subprocess.run([star, "COORD", "id1", "* COORD - d"], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(self.sess, "star-COORD")).read(), "id1\t* COORD - d\tsid-9\t1\n")   # field 4: the generation (F2, 80-fv-protocol-fixes)
        self.assertNotEqual(subprocess.run([star, "BOGUS", "a", "b"], env=self.env, capture_output=True).returncode, 0)
        open(os.path.join(self.sess, "star-COORD"), "w").write("id2\t* COORD - e\tsid-OTHER\n")   # a live successor's star: not ours to clear
        r = subprocess.run([star, "--clear", "COORD"], capture_output=True, text=True, env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("another session", r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.sess, "star-COORD")))
        open(os.path.join(self.sess, "star-COORD"), "w").write("id1\t* COORD - d\tsid-9\t1\n")   # field 4: the generation (F2, 80-fv-protocol-fixes)
        r = subprocess.run([star, "--clear", "COORD"], capture_output=True, text=True, env=self.env)   # --clear removes exactly that role's star
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.sess, "star-COORD")))
        self.assertNotEqual(subprocess.run([star, "--clear", "BOGUS"], env=self.env, capture_output=True).returncode, 0)

    def test_other_pid_is_not_us(self):
        open(os.path.join(self.sess, "sid-3.json"), "w").write(json.dumps({"session_id": "sid-3", "pid": 999999}))
        open(os.path.join(self.roles, "sid-3"), "w").write("coordinator\n")
        self.assertEqual(self.run_sh("role"), "interactive")

    # --- 80-rc-identity: the CLI names its own session (~/.claude/sessions/<pid>.json); H5 must record that pid, not its wrapper shell ---
    def cli_sessions(self, sid, pid=None):
        open(os.path.join(self.clisess, f"{pid or os.getpid()}.json"), "w").write(json.dumps({"sessionId": sid, "pid": pid or os.getpid()}))

    def test_sid_falls_back_to_cli_session_file_without_registry(self):
        self.assertEqual(self.run_sh("sid"), "")
        self.cli_sessions("sid-cli")
        self.assertEqual(self.run_sh("sid"), "sid-cli")
        open(os.path.join(self.roles, "sid-cli"), "w").write("strategist\n")
        self.assertEqual(self.run_sh("role"), "strategist")

    def test_cli_file_beats_stale_registry_entry_on_same_pid(self):   # /clear: same pid, new sid; the old registry entry survives kill -0
        self.cli_sessions("sid-new")
        open(os.path.join(self.sess, "sid-old.json"), "w").write(json.dumps({"session_id": "sid-old", "pid": os.getpid()}))
        self.assertEqual(self.run_sh("sid"), "sid-new")

    def test_registry_used_when_no_cli_file(self):
        open(os.path.join(self.sess, "sid-r.json"), "w").write(json.dumps({"session_id": "sid-r", "pid": os.getpid()}))
        self.assertEqual(self.run_sh("sid"), "sid-r")

    def test_overrides_ignored_without_test_flag(self):
        self.cli_sessions("sid-cli")
        env = {k: v for k, v in self.env.items() if k != "AGENTS_TEST"}
        out = subprocess.run([ROLE_SH, "sid"], capture_output=True, text=True, env=env).stdout.strip()
        self.assertNotEqual(out, "sid-cli")
        for f in ("agents/bin/role-ticket", "agents/hooks/session-start.sh", "agents/hooks/role-guard-wrapper.sh"):
            self.assertIn('AGENTS_TEST:-}" = 1', open(os.path.join(ROOT, f)).read(), f)

    def run_hook(self, sid):
        # the hook hardcodes the live REPO; run a copy of it pointed at the fixture (the real file is untouched)
        src = open(os.path.join(ROOT, "agents/hooks/session-start.sh")).read()
        hook = self.repo + "-session-start.sh"; self.addCleanup(os.remove, hook)
        open(hook, "w").write(src.replace("REPO=/home/agent/framework\n", f"REPO={self.repo}\n", 1)); os.chmod(hook, 0o755)
        self.assertIn(f"REPO={self.repo}", open(hook).read())
        inp = json.dumps({"session_id": sid, "cwd": "/tmp", "source": "startup"})
        # a wrapper shell whose own cmdline contains "claude" (as the real hook wrapper's does) - the old substring walk matched it
        subprocess.run(["bash", "-c", f"printf '%s' '{inp}' | {hook} >/dev/null; : /home/agent/.claude/claude-wrapper"], env=self.env, capture_output=True)
        return json.load(open(os.path.join(self.sess, sid + ".json")))

    def test_h5_records_cli_pid_not_wrapper_shell(self):
        self.cli_sessions("sid-h5")
        open(os.path.join(self.sess, "sid-h5-prev.json"), "w").write(json.dumps({"session_id": "sid-h5-prev", "pid": os.getpid()}))   # superseded by /clear
        d = self.run_hook("sid-h5")
        self.assertFalse(os.path.exists(os.path.join(self.sess, "sid-h5-prev.json")))   # H5 drops other entries on the same CLI pid
        self.assertEqual(d["pid"], os.getpid())   # the CLI stand-in (this python), not the bash wrapper that mentions "claude"
        self.assertEqual(self.run_sh("sid"), "sid-h5")

    def test_h5_no_cli_file_records_no_substring_match(self):
        self.env["CLAUDE_VERSIONS_DIR"] = self.repo + "-nov"
        pid = self.run_hook("sid-none")["pid"]   # fallback is exe/argv0-based: a CLI above this test may legitimately match, a bash wrapper never
        self.assertTrue(pid == 0 or open(f"/proc/{pid}/comm").read().strip() != "bash", pid)

    # --- 80-rc-identity Fix 2: one-time role tickets ---
    TICKET = os.path.join(ROOT, "agents/bin/role-ticket")

    def ticket(self, *a, **env):
        return subprocess.run([self.TICKET, *a], capture_output=True, text=True, env=dict(self.env, **env))

    def test_ticket_issue_claim_resolves_role(self):
        self.cli_sessions("sid-t")
        r = self.ticket("issue", "session_abc", "coordinator"); self.assertEqual(r.returncode, 0, r.stderr)
        tf = os.path.join(self.rstate, "tickets", "session_abc")
        self.assertEqual(oct(os.stat(tf).st_mode & 0o777), "0o600")
        self.assertEqual(self.run_sh("role"), "interactive")
        r = self.ticket("claim", "session_abc"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("role=coordinator", r.stdout)
        self.assertFalse(os.path.exists(tf))
        self.assertEqual(open(os.path.join(self.roles, "sid-t")).read().strip(), "coordinator")
        self.assertEqual(self.run_sh("role", AGENT_ROLE="worker"), "coordinator")   # equivalent to the role folder, and beats $AGENT_ROLE

    def test_ticket_claim_twice_and_missing_refuse(self):
        self.cli_sessions("sid-t2")
        self.assertNotEqual(self.ticket("claim", "session_nope").returncode, 0)
        self.ticket("issue", "session_x", "strategist")
        self.assertEqual(self.ticket("claim", "session_x").returncode, 0)
        r = self.ticket("claim", "session_x"); self.assertNotEqual(r.returncode, 0); self.assertIn("no ticket", r.stderr)

    def test_ticket_expired_refuses_and_is_removed(self):
        import time
        self.cli_sessions("sid-t3")
        os.makedirs(os.path.join(self.rstate, "tickets"))
        open(os.path.join(self.rstate, "tickets", "session_old"), "w").write(f"coordinator\t{int(time.time()) - 3600}\tadj\n")
        r = self.ticket("claim", "session_old"); self.assertNotEqual(r.returncode, 0); self.assertIn("expired", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.roles, "sid-t3")))
        self.assertFalse(os.path.exists(os.path.join(self.rstate, "tickets", "session_old")))

    def test_ticket_refusals_leave_no_role(self):
        self.assertNotEqual(self.ticket("issue", "session_y", "adjutant").returncode, 0)   # only the two scoped roles
        self.assertNotEqual(self.ticket("issue", "../x", "coordinator").returncode, 0)
        self.ticket("issue", "session_z", "coordinator")
        r = self.ticket("claim", "session_z"); self.assertNotEqual(r.returncode, 0); self.assertIn("cannot resolve", r.stderr)   # no sid: ticket kept
        self.assertTrue(os.path.exists(os.path.join(self.rstate, "tickets", "session_z")))
        self.cli_sessions("sid-t4"); open(os.path.join(self.roles, "sid-t4"), "w").write("adjutant\n")
        r = self.ticket("claim", "session_z"); self.assertNotEqual(r.returncode, 0); self.assertIn("already has a role", r.stderr)
        self.assertEqual(open(os.path.join(self.roles, "sid-t4")).read().strip(), "adjutant")

    def test_ticket_claim_refuses_on_ambiguous_registry(self):
        self.cli_sessions("sid-a")
        for n in ("sid-a", "sid-b"):
            open(os.path.join(self.sess, n + ".json"), "w").write(json.dumps({"session_id": n, "pid": os.getpid()}))
        self.ticket("issue", "session_amb", "coordinator")
        r = self.ticket("claim", "session_amb"); self.assertNotEqual(r.returncode, 0); self.assertIn("ambiguous", r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.rstate, "tickets", "session_amb")))
        self.assertFalse(os.path.exists(os.path.join(self.roles, "sid-a")))

    def test_ticket_claim_waits_for_a_late_ticket_then_refuses_after_timeout(self):
        import threading, time
        self.cli_sessions("sid-late")
        t0 = time.time(); r = self.ticket("claim", "session_never", ROLE_TICKET_WAIT="1")
        self.assertNotEqual(r.returncode, 0); self.assertIn("waited 1s", r.stderr); self.assertGreaterEqual(time.time() - t0, 1)
        threading.Timer(1.0, lambda: self.ticket("issue", "session_late", "strategist")).start()
        r = self.ticket("claim", "session_late", ROLE_TICKET_WAIT="10"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(self.roles, "sid-late")).read().strip(), "strategist")

    def test_ticket_issue_only_from_adjutant_like_roles(self):
        for me in ("worker", "coordinator", "strategist"):
            r = self.ticket("issue", "session_i" + me, "coordinator", AGENT_ROLE=me)
            self.assertNotEqual(r.returncode, 0, me); self.assertIn("refused", r.stderr)
        self.assertEqual(self.ticket("issue", "session_ok", "coordinator", AGENT_ROLE="adjutant").returncode, 0)
        self.assertEqual(self.ticket("issue", "session_ok2", "strategist", AGENT_ROLE="overmind").returncode, 0)

    def test_subagents_are_denied_role_ticket(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("rg", HOOK); rg = importlib.util.module_from_spec(spec); spec.loader.exec_module(rg)
        self.assertIn("role-ticket", rg.SUB_BIN_DENY)

    def test_sourceable(self):
        r = subprocess.run(["bash", "-c", f". {ROLE_SH}; AGENT_ROLE=overmind agent_role"], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.stdout, "overmind")


class HandoffCheck(Fixture):
    def check(self, rel="agents/state/handoffs/2026-10-25-1-x.md"):
        return subprocess.run(["python3", HANDOFF, "check", rel], capture_output=True, text=True, env=self.env)

    def ready(self, text=OPEN, title="* ADJ - t", status="idle", f3="\tcli-adj", sid="cli-adj", subject="handoff: 2026-10-25-1-x.md"):
        self.put("agents/state/handoffs/2026-10-25-1-x.md", text)
        self.put("agents/state/sessions/star-ADJ", f"adj-1\t{title}{f3}\n")
        self.commit(subject, "agents/state/handoffs/2026-10-25-1-x.md")
        self.agents([{"name": title, "status": status, "sessionId": sid}])

    def test_open(self):
        self.ready()
        self.assertEqual(self.check().returncode, 0)

    def test_uncommitted_working_copy_does_not_count(self):
        self.ready()
        self.put("agents/state/handoffs/2026-10-25-2-y.md", OPEN)
        r = self.check("agents/state/handoffs/2026-10-25-2-y.md")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not committed on main", r.stderr)

    def test_closed_in_main_blob_even_if_working_copy_open(self):
        self.ready(OPEN.replace("status: open", "status: closed"))
        self.put("agents/state/handoffs/2026-10-25-1-x.md", OPEN)
        self.assertEqual(self.check().returncode, 1)

    def test_forged_from(self):
        self.ready(OPEN.replace("adj-1", "evil"))
        self.assertEqual(self.check().returncode, 1)

    def test_no_field3_is_not_live(self):
        self.ready(f3="")
        self.assertEqual(self.check().returncode, 1)

    def test_title_match_with_other_session_id_is_not_live(self):
        self.ready(sid="someone-else")
        self.assertEqual(self.check().returncode, 1)

    def test_attribution_subject_must_be_handoff(self):
        self.ready(subject="stuff")
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("`handoff:` commit", r.stderr)

    def test_attribution_commit_must_touch_only_the_file(self):
        self.put("agents/state/other.txt", "x")
        self.put("agents/state/handoffs/2026-10-25-1-x.md", OPEN)
        self.put("agents/state/sessions/star-ADJ", "adj-1\t* ADJ - t\tcli-adj\n")
        self.commit("handoff: 2026-10-25-1-x.md")
        self.agents([{"name": "* ADJ - t", "status": "idle", "sessionId": "cli-adj"}])
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("touches other files", r.stderr)

    def test_attribution_origin_main_when_it_exists(self):
        self.ready()
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(self.check().returncode, 0)
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "later")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD~1")
        git(self.repo, "reset", "-q", "--soft", "HEAD~0")
        # an origin/main that does not contain the adding commit: point it at a sibling root
        git(self.repo, "checkout", "-q", "--orphan", "side"); git(self.repo, "commit", "-q", "--allow-empty", "-m", "root")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD"); git(self.repo, "checkout", "-q", "main")
        self.assertEqual(self.check().returncode, 1)

    def test_dead_adjutant(self):
        self.ready(status="dead")
        self.assertEqual(self.check().returncode, 1)

    def prev(self, line="adj-1\t* ADJ - old\tcli-old\n", age=3600):   # star-ADJ.prev: the replaced star, then the epoch it was saved
        self.put("agents/state/sessions/star-ADJ.prev", f"{line}{int(time.time()) - age}\n")

    def takeover(self, age):   # the handoff says from: adj-1; the star is now adj-2 (live cli-new); adj-1 is in .prev
        self.ready(f3="\tcli-new", sid="cli-new")
        self.put("agents/state/sessions/star-ADJ", "adj-2\t* ADJ - new\tcli-new\n")
        self.prev(age=age)

    def test_takeover_previous_star_in_window_counts(self):
        self.takeover(age=11 * 3600)
        self.assertEqual(self.check().returncode, 0)

    def test_takeover_previous_star_expired_does_not(self):
        self.takeover(age=13 * 3600)
        r = self.check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not the session in star-ADJ", r.stderr)

    def test_takeover_previous_star_still_needs_a_live_current_adjutant(self):
        self.takeover(age=3600)
        self.agents([{"name": "* ADJ - new", "status": "dead", "sessionId": "cli-new"}])
        self.assertEqual(self.check().returncode, 1)

    def test_takeover_previous_star_for_another_id_does_not_count(self):
        self.takeover(age=3600)
        self.prev(line="adj-0\t* ADJ - old\tcli-old\n")
        self.assertEqual(self.check().returncode, 1)

    def test_current_star_still_counts_without_a_prev_file(self):
        self.ready()
        self.assertEqual(self.check().returncode, 0)

    def test_lord_title_counts(self):
        self.ready(title="* LORD - t", f3="\tcli-lord", sid="cli-lord")
        os.rename(os.path.join(self.sess, "star-ADJ"), os.path.join(self.sess, "star-LORD"))
        self.assertEqual(self.check().returncode, 0)

    def test_title_must_be_adj_or_lord(self):
        self.ready(title="* MIND - t")
        self.assertEqual(self.check().returncode, 1)

    def test_outside_handoffs_dir(self):
        self.ready()
        self.put("agents/state/asks/x.md", OPEN)
        self.commit()
        self.assertEqual(self.check("agents/state/asks/x.md").returncode, 1)

    def test_field(self):
        self.ready(OPEN.replace("status: open", "status: open\nreview: design"))
        r = subprocess.run(["python3", HANDOFF, "field", "agents/state/handoffs/2026-10-25-1-x.md", "review"], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.stdout.strip(), "design")


# H1's two literals, built in pieces so this file (and any command that runs it) never spells them
H1_A = "notify" + ".notify"
H1_B = "mobile_app_second_" + "phone"
ADVICE = 'write "the broadcast service" and "the other device"'
HANDOFF_BIN = os.path.join(ROOT, "agents/bin/handoff")


class HandoffLint(Fixture):   # review 13 #6: handoff / ask text never spells the two names H1 guards
    def lint(self, *args, stdin=None):
        return subprocess.run(["python3", "-I", HANDOFF, "lint", *args], input=stdin, capture_output=True, text=True, env=self.env)

    def test_lint_refuses_each_literal_with_the_advice(self):
        for lit in (H1_A, H1_B, "x/" + H1_A.replace(".", "/"), "see " + H1_B + ", please"):
            r = self.lint("-", stdin="never call " + lit + " from a job\n")
            self.assertEqual(r.returncode, 1, lit)
            self.assertIn(ADVICE, r.stderr)

    def test_lint_passes_the_advised_wording_and_unrelated_text(self):
        r = self.lint("-", stdin='Never use the broadcast service or the other device. A notify call to the owner is fine; second_device is not a name.\n')
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_lint_reads_files_and_flags_only_the_bad_one(self):
        self.put("ok.md", "clean\n"); self.put("bad.md", "uses " + H1_A + "\n")
        r = self.lint(os.path.join(self.repo, "ok.md"), os.path.join(self.repo, "bad.md"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("bad.md", r.stderr); self.assertNotIn("ok.md", r.stderr)
        self.assertEqual(self.lint(os.path.join(self.repo, "missing.md")).returncode, 2)

    def new(self, what="clean what", words="the owner said do it", oob="nothing else", topic="🟦 t demo", extra=()):
        self.put("agents/state/sessions/star-ADJ", "adj-1\t* ADJ - t\tcli-adj\n")
        self.put("words.txt", words + "\n")
        return subprocess.run([HANDOFF_BIN, "new", "--topic", topic, "--id", "-", "--words", os.path.join(self.repo, "words.txt"), "--what", what, "--oob", oob, *extra, "demo-slug"],
                              capture_output=True, text=True, env=self.env)

    def handoffs(self):
        d = os.path.join(self.repo, "agents/state/handoffs")
        return os.listdir(d) if os.path.isdir(d) else []

    def test_new_refuses_a_literal_in_any_field_and_writes_nothing(self):
        for kw in ({"what": "do not touch " + H1_A}, {"words": "and also " + H1_B}, {"oob": "never " + H1_A}, {"topic": "🟦 " + H1_B + " demo"},
                   {"extra": ("--go", 'GO ask #1: "' + H1_A + '"')}):
            r = self.new(**kw)
            self.assertEqual(r.returncode, 2, (kw, r.stderr))
            self.assertIn(ADVICE, r.stderr)
            self.assertEqual(self.handoffs(), [], kw)

    def test_new_accepts_the_advised_wording(self):
        os.makedirs(os.path.join(self.repo, "agents/bin"))
        stub = os.path.join(self.repo, "agents/bin/commit-push"); open(stub, "w").write("#!/bin/sh\nexit 0\n"); os.chmod(stub, 0o755)
        r = self.new(what="never use the broadcast service or the other device")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.handoffs()), 1)

    def test_bin_lib_and_guard_bash_carry_the_same_pattern(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("handoff_lib", HANDOFF); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        with open(HANDOFF_BIN) as f: bin_src = f.read()
        with open(os.path.join(ROOT, "agents/hooks/guard-bash.sh")) as f: gb = f.read()
        self.assertIn("H1_RE='" + m.H1_RE.pattern + "'", bin_src)
        self.assertIn(m.H1_RE.pattern, gb)   # the literals H1 itself matches
        self.assertIn(ADVICE, m.H1_ADVICE); self.assertIn(ADVICE, bin_src)

    def test_handoff_lint_subcommand(self):
        self.put("ask.md", "the other device is off limits; " + H1_A + " too\n")
        r = subprocess.run([HANDOFF_BIN, "lint", os.path.join(self.repo, "ask.md")], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 2); self.assertIn(ADVICE, r.stderr)
        self.put("ask2.md", "the broadcast service and the other device\n")
        self.assertEqual(subprocess.run([HANDOFF_BIN, "lint", os.path.join(self.repo, "ask2.md")], capture_output=True, text=True, env=self.env).returncode, 0)
        self.assertEqual(subprocess.run([HANDOFF_BIN, "lint"], capture_output=True, text=True, env=self.env).returncode, 2)


class GuardUnits(unittest.TestCase):   # review 13: the reply path, star --clear COORD, log-message masking
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("rg_units", HOOK); cls.rg = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.rg)
        cls.B = cls.rg.RP + "/agents/bin/"

    def test_only_the_two_session_send_tools_are_new(self):
        self.assertEqual(self.rg.SEND_MCP, {"mcp__ccd_session_mgmt__send_message", "mcp__claude-code-remote__send_message"})
        self.assertFalse(self.rg.SEND_MCP & self.rg.MCP_OK)   # they are routed through message_checks, never the plain allowlist

    def test_idle_guard_json_is_protected_exactly_like_ceiling_json(self):   # R5 #28: its `close` mode submits "close out" into the adjutant's and the owner's tabs
        rg = self.rg
        ig, ceil = rg.S + "/idle-guard.json", rg.S + "/ceiling.json"
        self.assertIn(ig, rg.SUB_DENY); self.assertIn(ig, rg.SUB_CP_DENY)
        for role in ("coordinator", "strategist", "sub", "ro", "other"):
            self.assertEqual(rg.writable(role, ig), rg.writable(role, ceil), role)   # whatever the role may do to one it may do to the other
        for role in ("coordinator", "strategist", "sub", "ro"):
            self.assertFalse(rg.writable(role, ig), role)
        for coord in (True, "strategist", False):   # commit-push
            with self.assertRaises(rg.Deny, msg=coord):
                rg.commit_push_check(["-m", "idle: close", "agents/state/idle-guard.json"], rg.RP, coord)

    def test_retired_personas_are_not_spawnable(self):
        self.assertEqual(self.rg.SPAWN_OK, {"scout", "worker", "verifier", "on-call", "security", "design-review", "researcher"})

    def test_star_clear_coord_is_a_coordinator_shape(self):
        ok = lambda a: self.rg.argv_ok("star", a, "/")
        self.assertTrue(ok(["--clear", "COORD"])); self.assertTrue(ok(["COORD", "sid-1", "* COORD - d"]))
        for bad in (["--clear"], ["--clear", "ADJ"], ["--clear", "STRAT"], ["--clear", "COORD", "x"], ["clear", "COORD"]):
            self.assertFalse(ok(bad), bad)

    def test_mask_replaces_only_the_message_arguments(self):
        segs, text = self.rg.mask_log_calls(f"{self.B}drift classifier-deny 80-x 'worker: git commit was denied'", "/tmp")
        self.assertEqual(segs, [[self.B + "drift", "classifier-deny", "80-x", "MSG"]])
        self.assertNotIn("git commit", text)
        segs, text = self.rg.mask_log_calls(f"{self.B}act 80-x 'did git commit' --undo 'git revert x' --proof 'agents/state/handoffs/a.md'", "/tmp")
        self.assertEqual(segs[0][1:], ["80-x", "MSG", "--undo", "MSG", "--proof", "MSG"])
        segs, text = self.rg.mask_log_calls(f"{self.B}note-to-overmind 'git commit' && {self.B}drift a - 'rm -rf x'", "/tmp")
        self.assertEqual(len(segs), 2); self.assertNotIn("rm -rf", text)
        wt = self.rg.HOME + "/framework-wt/x/agents/bin/act"
        self.assertIsNotNone(self.rg.mask_log_calls(f"{wt} - 'git commit'", "/tmp"))

    def test_mask_fails_closed(self):
        m = lambda c: self.rg.mask_log_calls(c, "/tmp")
        d = self.B + "drift classifier-deny 80-x "
        for c in (f"cat README.md; {d}'git commit'", f"{d}'git commit' > /dev/null", f"{d}'git commit' 2>&1", f"{d}\"$(git commit -am x)\"", f"{d}'a $b'",
                  f"{d}`git commit`", f"{d}'' ", f"{d}'-x git commit'", f"{d}m <<EOF\ngit commit\nEOF", "drift classifier-deny 80-x 'git commit'",
                  "/tmp/agents/bin/drift classifier-deny 80-x 'git commit'", f"{self.B}drift classifier-deny 80-x", f"{self.B}act 80-x 'm' --state /tmp",
                  f"{self.B}act 80-x 'm' --undo", f"env {d}'git commit'", f"{self.B}rehydrate"):
            self.assertIsNone(m(c), c)

    def test_attended_attribution_tokens(self):   # merge trusts these in a verify record; the coordinator, the strategist and their subagents may not write them
        att = self.rg.attended
        for t in ("caller: adjutant", "Caller:  Interactive", "| a | b | By  Hand: ok |", "resolved by the adjutant: ok", "waiver: x", "  WAIVER: x — adjutant 2026-10-28T21:00:00Z", "x\nwaiver: y",
                  "- waiver: x", "* waiver: x", "> waiver: x", "   -   WAIVER: x", "x\n- waiver: y"):
            self.assertTrue(att(t), t)
        for sep in ("\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029", "\r\n"):   # merge reads text.splitlines(): so must the guard
            self.assertTrue(att("ok" + sep + "waiver: x"), repr(sep))
            self.assertTrue(att("ok" + sep + "- waiver: x"), repr(sep))
        for t in ("caller: coordinator · 2026-10-28", "see the waiver: policy", "by handle", "by the adjutants", "caller: adjutantship", "a handbook", "1. waiver: x", "| waiver: x |"):
            self.assertFalse(att(t), t)
        self.assertTrue(self.rg.in_reports(self.rg.RP + "/agents/state/evals/reports/x.verify.md"))
        self.assertTrue(self.rg.in_reports(self.rg.HOME + "/framework-wt/x/agents/state/evals/reports/y.verify.md"))
        for p in (self.rg.RP + "/agents/state/evals/reviews/x.md", self.rg.RP + "/agents/state/evals/reportsx/y.md", "/tmp/agents/state/evals/reports/y.md", self.rg.RP + "/agents/state/reports/x.md"):
            self.assertFalse(self.rg.in_reports(p), p)

    def merge_attended(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("merge_attended_pin", os.path.join(ROOT, "agents/lib/merge_attended.py"))
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m

    def test_waiver_prefix_is_the_one_merge_accepts(self):   # R2 #1: ONE pattern. The hook cannot import repo libs at runtime (installed beside ~/.claude/hooks), so it mirrors the prefix and this pins it
        m = self.merge_attended()
        self.assertTrue(m.WAIVER_RE.pattern.startswith(self.rg.WAIVER_LINE), (m.WAIVER_RE.pattern, self.rg.WAIVER_LINE))
        self.assertTrue(m.WAIVER_RE.flags & re.I and self.rg.WAIVER_RE.flags & re.I)
        ts = "2026-10-28T21:00:00Z"
        for line in (f"waiver: c — r — adjutant {ts}", f"- waiver: c - reason - adjutant {ts}", f"* waiver: c -- reason -- adjutant {ts}", f"> WAIVER: c – reason – adjutant {ts}", f"   -   waiver: c — rr — adjutant {ts}"):
            self.assertTrue(m.WAIVER_RE.match(line), line)   # merge would count it ...
            self.assertTrue(self.rg.attended(line), line)    # ... so the guard must refuse to write it
            self.assertTrue(self.rg.attended("ok\r" + line), line)

    def test_guard_is_a_superset_of_every_attribution_marker_merge_reads(self):
        m = self.merge_attended()
        recs = {"by hand cell": "| claim | PASS | by hand: ran it |\n", "by the adjutant cell": "| claim | PASS | by the adjutant: ran it |\n",
                "caller adjutant": "caller: adjutant · 2026-10-28T21:00\n", "caller interactive": "caller: interactive | 2026-10-28T21:00\n",
                "resolved line": "CHECK row 3 resolved 2026-10-28T21:00 by the adjutant\n"}
        for name, rec in recs.items():
            h = m.header(rec)
            self.assertTrue(h["caller"] in m.ATTENDED or h["resolved_ts"] or "by " in rec, name)   # merge would read it as a marker ...
            self.assertTrue(self.rg.attended(rec), name)                                       # ... so the guard refuses to write it
        self.assertFalse(self.rg.attended("caller: coordinator · 2026-10-28T21:00\n| claim | PASS | exit 0 |\n"))

    def test_waiver_inside_a_word_of_a_write_command(self):   # R3 #16: `echo 'waiver: …' >> record` has no line starting `waiver:` in the command TEXT
        rg = self.rg
        ts = "disk is full — adjutant 2026-10-28T21:00:00Z"
        aw = lambda cmd: rg.attended_write(cmd, rg.segments(cmd), "/tmp", set())
        for cmd in (f"echo 'waiver: {ts}' >> r.md", f'echo "waiver: {ts}" >> r.md', f"echo waiver: {ts} >> r.md", f"echo '- waiver: {ts}' >> r.md", f"echo - waiver: x >> r.md",
                    f"echo -e 'ok\\nwaiver: {ts}' >> r.md", f"printf 'ok\\nwaiver: {ts}\\n' >> r.md", f"printf 'ok\\r- waiver: x' >> r.md", f"printf 'ok\\x0bwaiver: x' >> r.md",
                    f"printf 'ok\\u2028waiver: x' >> r.md", f"printf 'ok\\012waiver: x' >> r.md", f"printf '%b' 'a\\nwaiver: x' >> r.md", f"cat >> r.md <<< 'waiver: x'",
                    f"printf 'a\\nwaiver: x\\n' | tee -a r.md", f"sed -i 's/^/waiver: {ts} /' r.md", f"sed -i 's|^|- waiver: x|' r.md", f"echo 'caller: adjutant' >> r.md", f"echo 'ran by hand' >> r.md"):
            self.assertTrue(aw(cmd), cmd)
        for cmd in ("echo 'rerun, all rows PASS' >> r.md", "echo 'no waiver needed' >> r.md", "echo 'see waiver: policy' >> r.md", "echo 'caller: coordinator · rerun' >> r.md",
                    "printf 'a\\nb\\n' >> r.md", "printf 'ok\\n' | tee -a r.md", "sed -i 's/CHECK/PASS/' r.md", "echo 'a1b\\x41' >> r.md"):
            self.assertFalse(aw(cmd), cmd)
        for raw, want in (("a\\nb", "a\nb"), ("a\\r- w", "a\r- w"), ("x\\x0by", "x\x0by"), ("x\\u2028y", "x y"), ("a\\012b", "a\nb"), ("\\f\\v", "\x0c\x0b"), ("no escapes", "no escapes"), ("\\q \\x0 \\u12", "\\q \\x0 \\u12")):
            self.assertEqual(rg.unesc(raw), want, raw)

    def test_edit_result_catches_a_token_split_over_two_edits(self):
        er = self.rg.edit_result
        self.assertTrue(self.rg.attended(er("caller: adj\n", {"old_string": "adj", "new_string": "adjutant"})))
        self.assertTrue(self.rg.attended(er("x by \n", {"edits": [{"old_string": "by ", "new_string": "by hand"}]})))
        self.assertTrue(self.rg.attended(er("a\nb\n", {"edits": [{"old_string": "a", "new_string": "caller:"}, {"old_string": "b", "new_string": "adjutant"}]})))   # across two MultiEdit steps
        self.assertFalse(self.rg.attended(er("caller: coordinator\n", {"old_string": "coordinator", "new_string": "coordinator (rerun)"})))

    def test_recipients_are_session_ids_never_the_title(self):   # R2 #4: field 2 of a star is free text any session can set
        d = tempfile.mkdtemp(prefix="rg-star-"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(d + "/agents/state/sessions")
        open(d + "/agents/state/sessions/star-ADJ", "w").write("adj-sid-1\t* ADJ - test\tcli-adj-1\n")
        open(d + "/agents/state/sessions/star-STRAT", "w").write("strat-sid-1\t* STRAT - test\tcli-strat-1\n")
        rg = load_guard(d)
        for tool in ("SendMessage", "mcp__ccd_session_mgmt__send_message", "mcp__claude-code-remote__send_message"):
            for to in ("adj-sid-1", "cli-adj-1"):   # fields 1 and 3
                rg.message_checks("coordinator", "s", {"to": to, "session_id": to, "message": "topic: x"}, None, tool)
                rg.message_checks("strategist", "s", {"to": to, "session_id": to, "message": "m"}, None, tool)
            for to in ("strat-sid-1", "cli-strat-1"):
                rg.message_checks("coordinator", "s", {"to": to, "session_id": to, "message": "fit? x"}, None, tool)
            for who, to in (("coordinator", "* ADJ - test"), ("coordinator", "* STRAT - test"), ("strategist", "* ADJ - test"), ("coordinator", "stranger")):
                with self.assertRaises(rg.Deny, msg=(who, tool, to)):
                    rg.message_checks(who, "s", {"to": to, "session_id": to, "message": "topic: x"}, None, tool)

    def test_substitution_still_denied_for_a_log_message(self):   # the masking never reaches the raw-text substitution / expansion checks
        with self.assertRaises(self.rg.Deny):
            self.rg.bash_checks("coordinator", f"{self.B}note-to-overmind \"$(cat README.md)\"", "/tmp")
        with self.assertRaises(self.rg.Deny):
            self.rg.bash_checks("sub", f"{self.B}drift a b \"$(git commit -am x)\"", "/tmp")
        self.rg.bash_checks("sub", f"{self.B}drift a b 'git commit was denied'", "/tmp")
        with self.assertRaises(self.rg.Deny):
            self.rg.bash_checks("sub", "git commit -am x", "/tmp")


ATT_REC = "# Verifier record — x — 2026-10-28T21:00\ncaller: adjutant · 2026-10-28T21:00\n| claim | cmd | expected | actual |\n| a | `true` | exit 0 | by hand: exit 0 |\n"
CLN_REC = "# Verifier record — x — 2026-10-28T21:00\ncaller: coordinator · 2026-10-28T21:00\n| claim | cmd | expected | actual |\n| a | `true` | exit 0 | exit 0 |\n"
REPORTS = "agents/state/evals/reports/"


class RecordGuard(Fixture):   # R2 #2/#3: attended records are the adjutant's: not edited, not committed, not copied out of git by a roled caller
    def setUp(self):
        super().setUp()
        self.rg = load_guard(self.repo)

    def path(self, name): return os.path.join(os.path.realpath(self.repo), REPORTS + name)

    def test_commit_refuses_an_attended_record_that_differs_from_main(self):
        self.put(REPORTS + "y.verify.md", ATT_REC)   # in the tree, never committed: differs from (absent on) main
        for coord in (True, "strategist", False):
            with self.assertRaises(self.rg.Deny, msg=coord) as c:
                self.rg.commit_push_check(["-m", "verify: y", REPORTS + "y.verify.md"], self.repo, coord)
            self.assertIn("attended attribution", str(c.exception))
            with self.assertRaises(self.rg.Deny, msg=coord):   # the whole folder carries it too
                self.rg.commit_push_check(["-m", "verify: y", REPORTS.rstrip("/")], self.repo, coord)

    def test_commit_allows_an_attended_record_identical_to_main_and_clean_records(self):
        self.put(REPORTS + "y.verify.md", ATT_REC); self.commit("handoff-free: record", REPORTS + "y.verify.md")
        self.rg.unattended_commit(self.path("y.verify.md"))   # identical to main: nothing to commit, nothing refused
        self.put(REPORTS + "c.verify.md", CLN_REC)
        self.rg.unattended_commit(self.path("c.verify.md"))
        self.rg.commit_push_check(["-m", "verify: c", REPORTS + "c.verify.md"], self.repo, True)
        self.rg.commit_push_check(["-m", "verify: c", REPORTS + "c.verify.md"], self.repo, "strategist")
        self.put(REPORTS + "x.json", '{"note": "by hand"}')   # only .md records count
        self.rg.unattended_commit(self.path("x.json"))

    def test_commit_refuses_an_attended_record_modified_since_main(self):
        self.put(REPORTS + "y.verify.md", ATT_REC); self.commit("record", REPORTS + "y.verify.md")
        self.put(REPORTS + "y.verify.md", ATT_REC + "| b | `true` | exit 0 | as of 2026-10-28T23:00:00 |\n")
        with self.assertRaises(self.rg.Deny):
            self.rg.unattended_commit(self.path("y.verify.md"))
        self.put(REPORTS + "y.verify.md", CLN_REC)   # a clean rewrite is not an attended record any more
        self.rg.unattended_commit(self.path("y.verify.md"))

    def test_git_show_of_an_attended_blob_is_a_source(self):   # `git show rev:record > new-record` carries the tokens in
        self.put(REPORTS + "y.verify.md", ATT_REC); self.put(REPORTS + "c.verify.md", CLN_REC); self.commit("records", REPORTS + "y.verify.md", REPORTS + "c.verify.md")
        segs = lambda n: [["git", "show", f"main:{REPORTS}{n}"]]
        self.assertTrue(self.rg.attended_write("git show x", segs("y.verify.md"), self.repo, {self.path("z.verify.md")}))
        self.assertFalse(self.rg.attended_write("git show x", segs("c.verify.md"), self.repo, {self.path("z.verify.md")}))
        self.assertFalse(self.rg.attended_write("git show x", [["git", "show", "main:agents/state/evals/reports/nope.md"]], self.repo, {self.path("z.verify.md")}))

    def test_owned_record_is_read_from_disk_whatever_the_edit_says(self):
        self.put(REPORTS + "y.verify.md", ATT_REC); self.put(REPORTS + "c.verify.md", CLN_REC)
        self.assertTrue(self.rg.attended(self.rg.rec_text(self.path("y.verify.md"))))
        self.assertFalse(self.rg.attended(self.rg.rec_text(self.path("c.verify.md"))))
        self.assertEqual(self.rg.rec_text(self.path("absent.verify.md")), "")
        with self.assertRaises(self.rg.Deny) as c:
            self.rg.owned_deny(self.path("y.verify.md"))
        self.assertIn("belongs to the adjutant", str(c.exception)); self.assertIn("re-run agents/bin/verify", str(c.exception))


class Wrapper(unittest.TestCase):
    W = os.path.join(ROOT, "agents/hooks/role-guard-wrapper.sh")

    def test_missing_guard_file_allows_with_a_note(self):
        t = tempfile.mkdtemp()
        try:
            w = os.path.join(t, "w.sh")
            open(w, "w").write(open(self.W).read().replace("/home/agent/.claude/hooks/role-guard.py", os.path.join(t, "nope.py")))
            r = subprocess.run(["bash", w], input="{}", capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (0, ""))
            self.assertIn("not installed", r.stderr)
            open(os.path.join(t, "nope.py"), "w").write("import sys; print('ran', sys.stdin.read())")
            self.assertIn("ran {}", subprocess.run(["bash", w], input="{}", capture_output=True, text=True).stdout)
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_missing_guard_file_denies_in_a_role_folder(self):   # 2026-10-26 #7: an unguarded role-folder session is denied, not allowed
        env = dict(os.environ, ROLE_GUARD_FILE="/nonexistent/role-guard.py")
        pre = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/home/agent/sessions/roles/coordinator"})
        r = subprocess.run(["bash", self.W], input=pre, capture_output=True, text=True, env=env)
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        ups = json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "hi", "cwd": "/home/agent/sessions/roles/strategist/sub"})
        self.assertEqual(json.loads(subprocess.run(["bash", self.W], input=ups, capture_output=True, text=True, env=env).stdout)["decision"], "block")
        other = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/home/agent/sessions/rolesx"})
        self.assertEqual(subprocess.run(["bash", self.W], input=other, capture_output=True, text=True, env=env).stdout, "")

    def test_missing_guard_file_denies_a_ticket_claimed_role(self):   # role file = coordinator/strategist, cwd anywhere
        t = tempfile.mkdtemp(); os.makedirs(os.path.join(t, "roles"))
        try:
            open(os.path.join(t, "roles", "sid-c"), "w").write("coordinator\n"); open(os.path.join(t, "roles", "sid-a"), "w").write("adjutant\n")
            env = dict(os.environ, ROLE_GUARD_FILE="/nonexistent/role-guard.py", AGENTS_TEST="1", ROLE_GUARD_STATE=t)
            def run(sid): return subprocess.run(["bash", self.W], input=json.dumps({"session_id": sid, "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/home/agent/sessions"}), capture_output=True, text=True, env=env).stdout
            self.assertEqual(json.loads(run("sid-c"))["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertEqual(run("sid-a"), ""); self.assertEqual(run("sid-none"), "")
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_install_copies_after_gates_only_and_checks(self):
        s = open(os.path.join(ROOT, "agents/bin/install")).read()
        self.assertIn("role-gates", s)
        self.assertLess(s.index("install_guard()"), s.index("check_guard || rc=1"))
        self.assertIn("role-guard-wrapper.sh", s)
        settings = open(os.path.join(ROOT, "agents/hooks/settings.role-guard.json")).read()
        self.assertIn("role-guard-wrapper.sh", settings)
        self.assertNotIn("framework/agents/hooks", settings)
        for t in ("mcp__ccd_session__start_session", "mcp__claude-code-remote__create_session", "|Read"):
            self.assertIn(t, settings)
        tab = open(os.path.join(ROOT, "hosts/node1/roles/coordinator/.claude/agents/coordinator-tab.md")).read()
        self.assertIn("JOB sessions: ask the adjutant", tab)
        self.assertEqual(tab.count("mcp__ccd_session__start_session"), 0)


if __name__ == "__main__":
    unittest.main()


class InstalledCopy(Fixture):
    FILES = ("agents/hooks/role-guard.py", "agents/hooks/role-guard-wrapper.sh", "agents/hooks/guard-bash.sh", "agents/lib/handoff.py")

    def test_guard_runs_from_flat_hooks_dir_and_install_check_compares_all(self):
        hd = tempfile.mkdtemp(prefix="rg-hooks-")
        try:
            env = dict(self.env, INSTALL_HOOKS_DIR=hd)
            chk = lambda: subprocess.run([os.path.join(ROOT, "agents/bin/install"), "--check"], capture_output=True, text=True, env=env).stdout
            self.assertEqual(chk().count("FAIL " + hd), 4)
            for f in self.FILES: shutil.copy(os.path.join(ROOT, f), hd)
            self.assertEqual(chk().count("ok   " + hd), 4)
            open(os.path.join(hd, "handoff.py"), "a").write("# drift\n")
            self.assertEqual(chk().count("FAIL " + hd), 1)
            shutil.copy(os.path.join(ROOT, "agents/lib/handoff.py"), hd)
            open(os.path.join(self.roles, "s1"), "w").write("coordinator\n")
            pl = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/home/agent/sessions/roles/coordinator",
                  "tool_input": {"command": self.repo + "/agents/bin/dispatch x agents/state/briefs/x.md --handoff agents/state/handoffs/nope.md"}}
            env["ROLE_GUARD_CEILING"] = "true"
            r = subprocess.run(["python3", os.path.join(hd, "role-guard.py")], input=json.dumps(pl), capture_output=True, text=True, env=env)
            self.assertIn("handoff refused", r.stdout)   # the sibling handoff.py was imported (a missing import would read CRASH)
        finally:
            shutil.rmtree(hd, ignore_errors=True)
