"""Tests for 80-adjutant: coordinate (scope, refusal, kill safety, ledger), langet, commit-push (two remotes, two concurrent
callers), finish-notice's ADJ-over-LORD wake, rotate's ADJ role, and the prompt invariants.
python3 -m unittest discover -s agents/tests/adjutant -v"""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AG = os.path.normpath(os.path.join(HERE, "../.."))
BIN = os.path.join(AG, "bin")
GENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null")


def run(cmd, **kw):
    env = kw.pop("env", None)
    return subprocess.run(cmd, capture_output=True, text=True, env=env or GENV, **kw)


class Coordinate(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="coord-")
        self.asks = os.path.join(self.repo, "agents/state/asks")
        os.makedirs(self.asks)
        os.makedirs(os.path.join(self.repo, "agents/state/runs"))
        self.ask = os.path.join(self.asks, "2026-10-25-1-sample.md")
        open(self.ask, "w").write("# ask\nwhat is blocking X?\n")
        self.env = dict(GENV, CLAUDE_BIN=os.path.join(HERE, "fake_claude.py"))

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def co(self, *args, action="view", **kw):
        env = dict(self.env, FAKE_ACTION=action)
        return run([sys.executable, os.path.join(BIN, "coordinate"), "--repo", self.repo, *args], env=env, **kw)

    def test_refuses_outside_asks_symlink_and_bad_name(self):
        other = os.path.join(self.repo, "agents/state/overlord.md")
        open(other, "w").write("x")
        for bad in (other, "/etc/passwd", os.path.join(self.asks, "..", "overlord.md")):
            r = self.co("--sync", bad)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("refused", r.stderr + r.stdout)
        link = os.path.join(self.asks, "2026-10-25-2-link.md")
        os.symlink(other, link)
        self.assertIn("symlink", self.co("--sync", link).stderr)
        badname = os.path.join(self.asks, "notes.md")
        open(badname, "w").write("x")
        self.assertIn("does not match", self.co("--sync", badname).stderr)
        self.assertEqual(open(other).read(), "x")

    def test_dry_scope_lists_only_the_ask_for_writes_and_no_curl(self):
        r = self.co("--dry", self.ask)
        self.assertEqual(r.returncode, 0, r.stderr)
        cmd = r.stdout
        self.assertIn("dontAsk", cmd)
        self.assertIn("Edit(/agents/state/asks/2026-10-25-1-sample.md)", cmd)
        self.assertIn("Write(/agents/state/asks/2026-10-25-1-sample.md)", cmd)
        allow = cmd.split("--allowedTools")[1].split("--disallowedTools")[0]
        self.assertEqual(len(re.findall(r"Edit\(|Write\(", allow)), 2)
        self.assertNotIn("Bash(curl", allow)
        self.assertNotIn("strategist run", allow)
        deny = cmd.split("--disallowedTools")[1].split("--output-format")[0]
        for must in ("Bash(kubectl*)", "Bash(* kubectl*)", "*>*", "* ~*", "* /*", "Bash(*$*)", "Bash(git grep*)", "Bash(git ls-files*)", "Bash(ls*sessions*)", "Bash(jq*env*)", "Bash(*agents/state*)", "Read(/agents/state/runs/**)", "sort*"):
            self.assertIn(must, deny)
        self.assertIn("Bash(agents/bin/kread *)", allow)
        self.assertNotIn("Bash(kubectl", allow)
        for reader in ("Bash(cat", "Bash(head", "Bash(tail", "Bash(grep", "Bash(find"):
            self.assertNotIn(reader, allow)
            self.assertIn(reader.replace("(", "(") + "*)", deny)   # denied by name: the harness runs some read-only commands in dontAsk mode whatever the allow list says
        self.assertIn("--max-turns 15", cmd)
        self.assertIn("--max-budget-usd 0.75", cmd)
        self.assertIn("--model sonnet", cmd)

    def test_sync_view_lands_and_ledger_row(self):
        r = self.co("--sync", self.ask)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        txt = open(self.ask).read()
        self.assertTrue(txt.startswith("# ask\nwhat is blocking X?\n"))
        self.assertEqual(txt.count("## View "), 1)
        rows = open(os.path.join(self.repo, "agents/state/costs.tsv")).read().strip().split("\n")
        f = rows[-1].split("\t")
        self.assertEqual((f[1], f[2], f[7]), ("coordinate", "sonnet", "attended"))

    def test_parallel_runs_get_their_own_files_and_ledger_rows(self):
        """10-25 21:49: five asks launched in one second shared one stream/.orig/.out and every row was no-result-event."""
        asks = []
        for n in range(2, 6):
            f = os.path.join(self.asks, "2026-10-25-%d-par.md" % n)
            open(f, "w").write("# ask %d\n" % n)
            asks.append(f)
        env = dict(self.env, FAKE_ACTION="view", FAKE_SLEEP="1.5")
        procs = [subprocess.Popen([sys.executable, os.path.join(BIN, "coordinate"), "--repo", self.repo, "--sync", f], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for f in asks]
        outs = [p.communicate() for p in procs]
        for p, (o, e) in zip(procs, outs):
            self.assertEqual(p.returncode, 0, o + e)
        for f in asks:
            self.assertEqual(open(f).read().count("## View "), 1)
        runs = os.listdir(os.path.join(self.repo, "agents/state/runs"))
        for ext in (".jsonl", ".orig"):
            self.assertEqual(len([x for x in runs if x.startswith("coordinate-") and x.endswith(ext)]), 4, runs)
        rows = [l.split("\t") for l in open(os.path.join(self.repo, "agents/state/costs.tsv")).read().strip().split("\n")[1:]]
        self.assertEqual(len(rows), 4)
        for f in rows:
            self.assertEqual((f[3], f[4], f[6]), ("3", "0.05", "success"), f)

    def test_ledger_survives_a_torn_line_and_a_trailing_event(self):
        r = run([sys.executable, os.path.join(BIN, "coordinate"), "--repo", self.repo, "--sync", self.ask], env=dict(self.env, FAKE_ACTION="view", FAKE_JUNK="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        f = open(os.path.join(self.repo, "agents/state/costs.tsv")).read().strip().split("\n")[-1].split("\t")
        self.assertEqual((f[3], f[4], f[6]), ("3", "0.05", "success"))

    def test_replaced_ask_file_is_still_refused(self):
        env = dict(self.env, FAKE_ACTION="view", FAKE_SLEEP="2")
        p = subprocess.Popen([sys.executable, os.path.join(BIN, "coordinate"), "--repo", self.repo, "--sync", self.ask], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(0.8)
        shutil.copy(self.ask, self.ask + ".bak"); os.replace(self.ask + ".bak", self.ask)   # an editor's atomic replace: new inode
        o, e = p.communicate()
        self.assertEqual(p.returncode, 1)
        self.assertIn("changed identity", e); self.assertIn("inode", e)

    def test_damage_is_restored_and_failure_view_written(self):
        r = self.co("--sync", self.ask, action="damage")
        self.assertEqual(r.returncode, 1)
        txt = open(self.ask).read()
        self.assertTrue(txt.startswith("# ask\nwhat is blocking X?\n"))
        self.assertIn("restored the ask file", txt)
        self.assertNotIn("## View truncated", txt)

    def test_kill_mid_write_leaves_the_original_and_a_failed_view(self):
        r = self.co("--sync", "--timeout", "2", self.ask, action="hang")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        txt = open(self.ask).read()
        self.assertNotIn("half writ", txt)
        self.assertIn("killed after 2 s", txt)
        self.assertTrue(txt.startswith("# ask\nwhat is blocking X?\n"))
        snaps = [x for x in os.listdir(os.path.join(self.repo, "agents/state/runs")) if x.endswith(".orig")]
        self.assertEqual(len(snaps), 1)
        self.assertEqual(open(os.path.join(self.repo, "agents/state/runs", snaps[0])).read(), "# ask\nwhat is blocking X?\n")

    def test_detached_wait_prints_the_view(self):
        r = self.co("--wait", "20", self.ask)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("## View 2026-10-25T19:00:00", r.stdout)
        self.assertIn("route: scout", r.stdout)

    def test_wait_is_capped_and_a_slow_run_does_not_block(self):
        import time
        t = time.time()
        r = self.co("--wait", "3", self.ask, action="hang")
        self.assertLess(time.time() - t, 15)
        self.assertIn("still running", r.stdout + r.stderr)
        time.sleep(0.5)

    def test_no_view_written_gets_a_failed_view(self):
        r = self.co("--sync", self.ask, action="noview")
        self.assertEqual(r.returncode, 1)
        self.assertIn("without writing a View", open(self.ask).read())


class Langet(unittest.TestCase):
    def test_refuses_non_lan_and_smuggled_hosts(self):
        for u in ("http://evil.example/?x=.infra.example/", "http://a.infra.example@evil.com/", "http://192.0.2.1.evil.com/",
                  "https://x.infra.example/$(id)", "ftp://x.infra.example/", "http://infra.example.evil.com/", "file:///etc/passwd",
                  "http://sab.infra.example/api?mode=shutdown", "http://x.infra.example/api?apikey=abc", "http://192.0.2.10/library/sections/1/refresh",
                  "http://192.0.2.10/:/scrobble?key=1", "http://198.18.0.11/", "http://192.0.2.10:6443/version",
                  "http://192.0.2.011/", "http://192.0.2.10:06443/", "http://192.0.2.300/", "http://x.infra.example/library/sections/1/%72efresh"):
            r = run([os.path.join(BIN, "langet"), u])
            self.assertEqual(r.returncode, 2, u)
        self.assertEqual(run([os.path.join(BIN, "langet")]).returncode, 2)

    def test_accepts_lan_shapes_before_the_network(self):
        fake = tempfile.mkdtemp()
        open(os.path.join(fake, "curl"), "w").write('#!/bin/sh\necho "CURL $@"\n')
        os.chmod(os.path.join(fake, "curl"), 0o755)
        env = dict(GENV, PATH=fake + ":" + os.environ["PATH"])
        for u in ("http://board.infra.example/board.json", "https://sonarr.infra.example/api/v3/health?x=1", "http://192.0.2.10:8123/api/"):
            r = run([os.path.join(BIN, "langet"), u], env=env)
            self.assertEqual(r.returncode, 0, u)
            self.assertIn("--max-redirs 0", r.stdout)
            self.assertIn("-- " + u, r.stdout)
        shutil.rmtree(fake)


class Kread(unittest.TestCase):
    def k(self, *a):
        return run([os.path.join(BIN, "kread"), *a])

    def test_refuses_everything_off_the_list_before_touching_the_cluster(self):
        for a in (("get", "secrets"), ("get", "SECRETS", "-n", "default"), ("get", "configmaps", "-A"), ("get", "pods", "-o", "json"),
                  ("get", "pods", "-Aojson"), ("get", "pods", "--server=x"), ("get", "pods", "--template", "x"), ("delete", "pods", "x"),
                  ("describe", "helmcharts"), ("describe", "pods", "-A"), ("logs", "x", "--tail", "9999"), ("get", "pods", "-n", "a b"), ("get", "pods", "-n", "x", "-A"), ("get",), ()):
            r = self.k(*a)
            self.assertEqual(r.returncode, 2, (a, r.stdout, r.stderr))

    def test_redactor_hides_credential_shaped_values(self):
        d = tempfile.mkdtemp()
        open(os.path.join(d, "kubectl"), "w").write("""#!/bin/sh
cat <<'EOT'
    Environment:
      DB_PASSWORD:  hunter2
      LOG_LEVEL:  debug
      API_TOKEN=abc123
      url=https://user:pw123@host.example/x
      Authorization: Bearer abcdefgh12345678
      jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.sig
      {"access_token":"jsonsecret1","level":"info"}
      "password": "jsonpw2"
EOT
""")
        os.chmod(os.path.join(d, "kubectl"), 0o755)
        r = run([os.path.join(BIN, "kread"), "describe", "nodes"], env=dict(GENV, PATH=d + ":" + os.environ["PATH"]))
        refused = run([os.path.join(BIN, "kread"), "describe", "pods", "-n", "default"], env=dict(GENV, PATH=d + ":" + os.environ["PATH"]))
        shutil.rmtree(d)
        self.assertNotEqual(refused.returncode, 0)   # security 10-25: no describe on workload kinds (env literals)
        self.assertIn("workload", refused.stderr + refused.stdout)
        for leak in ("hunter2", "abc123", "pw123", "abcdefgh12345678", "eyJhbGci", "jsonsecret1", "jsonpw2"):
            self.assertNotIn(leak, r.stdout)
        self.assertIn("LOG_LEVEL:  debug", r.stdout)


class CommitPush(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cp-")
        d = self.d
        for n in ("origin.git", "forgejo.git"):
            run(["git", "init", "-q", "--bare", "-b", "main", os.path.join(d, n)])
        self.work = os.path.join(d, "work")
        run(["git", "clone", "-q", os.path.join(d, "origin.git"), self.work])
        g = lambda *a: run(["git", "-C", self.work, *a])
        g("checkout", "-q", "-b", "main")
        open(os.path.join(self.work, "seed"), "w").write("s\n")
        g("add", "seed"); g("commit", "-qm", "seed")
        g("remote", "add", "forgejo", os.path.join(d, "forgejo.git"))
        g("remote", "set-url", "--add", "--push", "origin", os.path.join(d, "origin.git"))   # origin pushes to BOTH, as the real one does
        g("remote", "set-url", "--add", "--push", "origin", os.path.join(d, "forgejo.git"))
        g("push", "-q", "origin", "main")
        self.g = g
        self.env = dict(GENV, STATUS_LOCK_FILE=os.path.join(d, ".lock"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def cp(self, msg, *paths, env=None):
        return run([os.path.join(BIN, "commit-push"), "-C", self.work, "-m", msg, *paths], env=env or self.env)

    def tip(self, bare):
        return run(["git", "--git-dir", os.path.join(self.d, bare), "rev-parse", "main"]).stdout.strip()

    def _advance_origin(self, name, text):   # another clone pushes a change to `name` so origin/main moves ahead of ours
        other = os.path.join(self.d, "other")
        run(["git", "clone", "-q", os.path.join(self.d, "origin.git"), other])
        open(os.path.join(other, name), "w").write(text)
        run(["git", "-C", other, "add", name]); run(["git", "-C", other, "commit", "-qm", "other " + name]); run(["git", "-C", other, "push", "-q", "origin", "main"])

    def test_unrelated_dirty_file_is_restored_and_no_autostash_left(self):   # review 11 (drift 10-26 10:08)
        open(os.path.join(self.work, "seed2"), "w").write("x\n"); self.g("add", "seed2"); self.g("commit", "-qm", "seed2"); self.g("push", "-q", "origin", "main")
        self._advance_origin("moved", "m\n")
        open(os.path.join(self.work, "seed"), "w").write("dirty unrelated edit\n")   # tracked, unrelated: the rebase must autostash it
        open(os.path.join(self.work, "mine"), "w").write("mine\n")
        r = self.cp("mine commit", "mine")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.g("stash", "list").stdout.strip(), "")
        self.assertEqual(open(os.path.join(self.work, "seed")).read(), "dirty unrelated edit\n")

    def test_leftover_autostash_is_reported_and_exit_nonzero(self):   # a stash pop that conflicts leaves the entry: never silent, never exit 0
        self._advance_origin("seed", "upstream change\n")
        open(os.path.join(self.work, "seed"), "w").write("conflicting local edit\n")
        open(os.path.join(self.work, "mine"), "w").write("mine\n")
        r = self.cp("mine commit", "mine")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("LEFTOVER AUTOSTASH", r.stderr)
        self.assertNotEqual(self.g("stash", "list").stdout.strip(), "")

    def test_two_concurrent_callers_both_land_on_both_remotes(self):
        for n in ("a", "b"):
            open(os.path.join(self.work, n), "w").write(n)
        open(os.path.join(self.work, "unrelated"), "w").write("someone else's half edit")  # must not be swept in
        out = {}
        ts = [threading.Thread(target=lambda n=n: out.__setitem__(n, self.cp("commit " + n, n))) for n in ("a", "b")]
        [t.start() for t in ts]; [t.join() for t in ts]
        for n in ("a", "b"):
            self.assertEqual(out[n].returncode, 0, out[n].stdout + out[n].stderr)
            self.assertIn("forgejo/main == local", out[n].stdout)
        head = self.g("rev-parse", "HEAD").stdout.strip()
        self.assertEqual((self.tip("origin.git"), self.tip("forgejo.git")), (head, head))
        subjects = self.g("log", "--format=%s").stdout.split("\n")
        self.assertIn("commit a", subjects); self.assertIn("commit b", subjects)
        self.assertNotIn("unrelated", self.g("ls-tree", "-r", "--name-only", "HEAD").stdout)
        self.assertIn("unrelated", self.g("status", "--porcelain").stdout)

    def test_remote_ahead_rebases_and_keeps_the_commit(self):
        other = os.path.join(self.d, "other")
        run(["git", "clone", "-q", os.path.join(self.d, "origin.git"), other])
        open(os.path.join(other, "theirs"), "w").write("t")
        run(["git", "-C", other, "add", "theirs"]); run(["git", "-C", other, "commit", "-qm", "theirs"])
        run(["git", "-C", other, "push", "-q", "origin", "main"])
        run(["git", "-C", other, "push", "-q", os.path.join(self.d, "forgejo.git"), "main"])
        open(os.path.join(self.work, "mine"), "w").write("m")
        r = self.cp("mine", "mine")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        log = self.g("log", "--format=%s").stdout.split("\n")
        self.assertEqual(log[:2], ["mine", "theirs"])
        self.assertEqual(self.tip("origin.git"), self.tip("forgejo.git"))

    def test_disagreeing_remotes_are_reported_and_nothing_is_forced(self):
        run(["git", "init", "-q", "--bare", "-b", "main", os.path.join(self.d, "forgejo2.git")])
        self.g("remote", "set-url", "forgejo", os.path.join(self.d, "forgejo2.git"))   # forgejo has no main: ls-remote is empty
        open(os.path.join(self.work, "x"), "w").write("x")
        r = self.cp("x", "x")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("REMOTES DISAGREE", r.stderr)
        self.assertIn("forgejo=unreachable", r.stderr)

    def test_pathspec_magic_is_a_literal_name_not_the_whole_repo(self):
        open(os.path.join(self.work, "other"), "w").write("not mine")
        open(os.path.join(self.work, "mine"), "w").write("m")
        r = self.cp("magic", ":/")   # with literal pathspecs this names a file called ':/', which does not exist
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("other", self.g("ls-tree", "-r", "--name-only", "HEAD").stdout)

    def test_refuses_broad_paths_and_missing_message(self):
        for p in (".", "-A", "*.md"):
            self.assertEqual(self.cp("m", p).returncode, 2, p)
        self.assertEqual(run([os.path.join(BIN, "commit-push"), "-C", self.work, "seed"], env=self.env).returncode, 2)

    def test_busy_lock_runs_nothing(self):
        lock = subprocess.Popen(["flock", self.env["STATUS_LOCK_FILE"], "sleep", "5"])
        import time; time.sleep(0.5)
        open(os.path.join(self.work, "y"), "w").write("y")
        r = run([os.path.join(BIN, "commit-push"), "-C", self.work, "-w", "1", "-m", "y", "y"], env=self.env)
        lock.kill(); lock.wait()
        self.assertEqual(r.returncode, 99)
        self.assertNotIn("y", self.g("log", "--format=%s").stdout.split("\n"))


class Wake(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fn-")
        os.makedirs(os.path.join(self.d, "agents/bin")); os.makedirs(os.path.join(self.d, "agents/state/sessions")); os.makedirs(os.path.join(self.d, "agents/state/runs"))
        open(os.path.join(self.d, "agents/bin/notify"), "w").write("#!/bin/sh\n--channel\n")   # the --channel grep only
        self.env = dict(GENV, FN_REPO=self.d, FN_SESSIONS=os.path.join(self.d, "agents/state/sessions"), STRATEGIST_NO_DEFER="1")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def star(self, role, sid):
        open(os.path.join(self.d, "agents/state/sessions/star-" + role), "w").write("%s\t* %s - x\n" % (sid, role))

    def fn(self):
        return run([os.path.join(BIN, "finish-notice"), "80-adjutant", "--dry-run"], env=self.env).stdout

    def test_both_starred_wakes_exactly_one_and_prefers_adj(self):
        self.star("LORD", "session_LORDLORD"); self.star("ADJ", "session_ADJADJ")
        out = self.fn()
        self.assertIn("session_ADJADJ", out)
        self.assertNotIn("session_LORDLORD", out)
        self.assertEqual(out.count("dry-run wake"), 1)

    def test_lord_only_is_the_fallback(self):
        self.star("LORD", "session_LORDLORD")
        self.assertIn("session_LORDLORD", self.fn())

    def test_adj_star_that_is_not_a_session_falls_back_to_lord(self):
        self.star("ADJ", "garbage"); self.star("LORD", "session_LORDLORD")
        self.assertIn("session_LORDLORD", self.fn())

    LOC = "local_00000000-0000-4000-8000-a2c5a84d4b25"

    def test_local_desktop_session_uses_sendmessage_by_title(self):   # 2026-10-25
        open(os.path.join(self.d, "agents/state/sessions/star-ADJ"), "w").write("%s\t* ADJ - wake\n" % self.LOC)
        out = self.fn()
        self.assertIn('SendMessage to peer named "* ADJ - wake"', out)
        self.assertIn(self.LOC, out)
        self.assertNotIn("RemoteTrigger", out)

    def test_local_id_and_title_are_validated(self):
        open(os.path.join(self.d, "agents/state/sessions/star-ADJ"), "w").write("%s\t$(touch x)\"; `id`\n" % self.LOC)
        out = self.fn()
        self.assertNotIn("$(", out); self.assertNotIn("`", out)
        self.star("ADJ", "local_nothex"); self.star("LORD", "session_LORDLORD")
        self.assertIn("session_LORDLORD", self.fn())

    def test_no_star_skips(self):
        self.assertIn("no starred ADJ (or LORD) session", self.fn())


class Rotate(unittest.TestCase):
    def test_record_accepts_adj_and_writes_star_adj(self):
        d = tempfile.mkdtemp()
        args = [os.path.join(BIN, "rotate"), "record", "--role", "ADJ", "--old", "session_old", "--carry", "agents/state/carry/adjutant.md",
                "--title", "✓ ADJ - a", "--new", "session_new", "--star-title", "* ADJ - a (cont.)"]
        # 80-fv-protocol-fixes r2 (F2-F4 CAS): no star → rotate writes none (the successor's own start writes it, with field 3)
        r = run(args, env=dict(GENV, ROTATE_STATE=d))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(d, "sessions/star-ADJ")))
        # the predecessor's star → moved to the successor
        os.makedirs(os.path.join(d, "sessions"), exist_ok=True)
        open(os.path.join(d, "sessions/star-ADJ"), "w").write("session_old\t* ADJ - a\tcli-old\n")
        r = run(args, env=dict(GENV, ROTATE_STATE=d))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(open(os.path.join(d, "sessions/star-ADJ")).read().startswith("session_new"))
        self.assertEqual(run([os.path.join(BIN, "rotate"), "record", "--role", "X", "--old", "a", "--carry", "c", "--title", "t"], env=dict(GENV, ROTATE_STATE=d)).returncode, 2)
        shutil.rmtree(d)


class Prompts(unittest.TestCase):
    def read(self, rel):
        return open(os.path.join(AG, rel)).read()

    def test_adjutant_prompt_size_and_no_by_hand_state(self):
        p = os.path.join(AG, "prompts/adjutant.md")
        self.assertLessEqual(os.path.getsize(p), 9810)
        t = self.read("prompts/adjutant.md")
        for m in re.finditer(r"Recently closed|archive-state", t):
            self.fail("adjutant.md mentions %r — by-hand closing must not be described" % m.group(0))
        self.assertIn("You never move, close, block or archive", t)
        self.assertIn("agents/bin/commit-push", t)
        self.assertIn("agents/bin/coordinate", t)

    def test_overlord_prompt_is_a_pointer(self):
        t = self.read("prompts/overlord.md")
        self.assertLessEqual(len(t.strip().split("\n")), 4)
        self.assertIn("adjutant.md", t)

    def test_skills(self):
        root = os.path.normpath(os.path.join(AG, "../.claude/skills"))
        a = open(os.path.join(root, "adjutant/SKILL.md")).read()
        o = open(os.path.join(root, "overlord/SKILL.md")).read()
        self.assertIn("ROLE=`ADJ`", a)
        self.assertIn("prompts/adjutant.md", a)
        self.assertIn("Alias of adjutant until 2026-11-25", o)
        self.assertEqual(a.split("---", 2)[2], o.split("---", 2)[2])

    def test_lord_survives_only_as_fallback_or_alias(self):
        ok = re.compile(r"fallback|read.*as ADJ|star-LORD|pre-2026-10-25|before 2026-10-25|`LORD`|ADJ/LORD|LORD - |LORD fallback|alias|\(or LORD\)|else LORD|\bLORD\b.*(while it exists|until 2026-11-25)|ADJ \(or LORD\)", re.I)
        bad = []
        for rel in ("prompts/adjutant.md", "prompts/session-title.md", "prompts/sweep.md", "prompts/rotation.md", "prompts/job.md", "bin/finish-notice", "bin/rotate", "bin/dispatch", "bin/board", "hooks/session-start.sh"):
            for n, l in enumerate(self.read(rel).split("\n"), 1):
                if re.search(r"\bLORD\b", l) and "ADJ" not in l and not ok.search(l):
                    bad.append("%s:%d: %s" % (rel, n, l.strip()[:100]))
        self.assertEqual(bad, [])

    def test_sweep_knows_adj(self):
        t = self.read("prompts/sweep.md")
        self.assertIn("`ADJ - `", t)
        self.assertIn("star-ADJ", t)


if __name__ == "__main__":
    unittest.main()
