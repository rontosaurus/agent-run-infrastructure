"""agents/bin/notify publishes to the hub (topic = channel) and falls back to the HA push; alerts stay on the HA push (50-notify-hub, step 1).
Everything runs against LOCAL STUB HTTP servers on 127.0.0.1: no real hub, no HA, no phone. AGENTS_TEST=1 switches on the test-only hooks
(NTFY_URL, NTFY_TEST_TOKEN, NOTIFY_HA_URL, NOTIFY_HA_TOKEN); a fake kubectl on PATH keeps any cluster read from happening.
    python3 -m unittest discover -s agents/tests/state -p 'test_notify_hub.py'
"""
import base64, http.server, json, os, shutil, socket, subprocess, tempfile, threading, unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), "../../.."))
NOTIFY = os.path.join(REPO, "agents/bin/notify")
LIB = os.path.join(REPO, "agents/lib/ntfy_publish.sh")
FAKE_TOKEN = "tk_" + "A" * 29            # shape-valid, not a real credential
HA_TOKEN = ("fake-credential-for-tests")


class Stub:
    """Records every request; answers from a list of status codes (the last one repeats)."""
    def __init__(self, codes):
        self.codes, self.hits = list(codes), []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                outer.hits.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": self.rfile.read(n).decode("utf-8", "replace")})
                c = outer.codes.pop(0) if len(outer.codes) > 1 else outer.codes[0]
                self.send_response(c); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")

            def log_message(self, *a): pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self): self.srv.shutdown(); self.srv.server_close()


def dead_url():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return "http://127.0.0.1:%d" % p


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "bin"); os.mkdir(self.bin)
        k = os.path.join(self.bin, "kubectl")
        open(k, "w").write("#!/bin/sh\necho 'fake kubectl: no cluster in tests' >&2\nexit 1\n"); os.chmod(k, 0o755)
        self.stubs = []

    def tearDown(self):
        for s in self.stubs: s.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def stub(self, *codes):
        s = Stub(codes); self.stubs.append(s); return s

    def env(self, hub, ha, **extra):
        e = dict(os.environ, AGENTS_TEST="1", PATH=self.bin + ":" + os.environ["PATH"], PUSH_STATE_DIR=self.d, PUSH_BUDGET="5",
                 PUSH_COSTS_FILE=os.path.join(self.d, "costs.tsv"), NTFY_URL=hub, NTFY_TEST_TOKEN=FAKE_TOKEN, NTFY_RETRY_SLEEP="0",
                 NOTIFY_HA_URL=ha, NOTIFY_HA_TOKEN=HA_TOKEN)
        e.pop("NOTIFY_HUB", None); e.update(extra)
        return e

    def run_notify(self, env, *args):
        return subprocess.run([NOTIFY, *args], env=env, capture_output=True, text=True, timeout=60)

    def record_kubectl(self):
        """Any kubectl call at all leaves a line in the returned path."""
        log = os.path.join(self.d, "kubectl.log")
        k = os.path.join(self.bin, "kubectl")
        open(k, "w").write('#!/bin/sh\necho "$*" >> %s\nexit 1\n' % log); os.chmod(k, 0o755)
        return log

    def fallback_log(self): return os.path.join(self.d, "notify-fallback.log")

    def count(self):
        import glob
        fs = glob.glob(os.path.join(self.d, "push-count-*"))
        return int(open(fs[0]).read().strip() or 0) if fs and open(fs[0]).read().strip() else 0

    # --- the hub path
    def test_hub_success_is_the_only_path(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "asks", "Ask #7", "a question", "https://claude.ai/code/abc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("notify: sent to owner_phone (hub, topic asks)", r.stdout)
        self.assertEqual(len(hub.hits), 1); self.assertEqual(ha.hits, [])        # one path per notice
        h = hub.hits[0]
        self.assertEqual(h["path"], "/asks"); self.assertEqual(h["body"], "a question")
        self.assertEqual(h["headers"]["authorization"], "Bearer " + FAKE_TOKEN)
        self.assertEqual(h["headers"]["title"], "Ask #7"); self.assertEqual(h["headers"]["click"], "https://claude.ai/code/abc")
        self.assertEqual(h["headers"]["priority"], "4")
        self.assertEqual(self.count(), 1)                                         # budget unchanged: a hub send counts

    def test_never_actions_attach_and_no_cache_header_for_ordinary_topics(self):
        hub, ha = self.stub(200), self.stub(200)
        self.run_notify(self.env(hub.url, ha.url), "--channel", "info", "t", "m")
        hs = hub.hits[0]["headers"]
        for bad in ("actions", "x-actions", "action", "attach", "x-attach", "a", "filename", "x-filename", "cache", "x-cache"):
            self.assertNotIn(bad, hs, bad)

    def test_topic_priority_map_and_default_is_info(self):
        for args, topic, prio in ((("--channel", "asks"), "asks", "4"), (("--channel", "info"), "info", "3"), ((), "info", "3")):
            hub, ha = self.stub(200), self.stub(200)
            r = self.run_notify(self.env(hub.url, ha.url), *args, "t", "m")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((hub.hits[0]["path"], hub.hits[0]["headers"]["priority"]), ("/" + topic, prio), args)

    def test_hostile_text_cannot_add_headers_or_read_files(self):
        hub, ha = self.stub(200), self.stub(200)
        open(os.path.join(self.d, "secret.txt"), "w").write("FILE-CONTENT")
        title = 'x\r\nActions: view, evil, http://e\r\nAttach: http://e/f'
        msg = '@' + os.path.join(self.d, "secret.txt") + ' "quoted" \\ back\nline2'
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "info", title, msg)
        self.assertEqual(r.returncode, 0, r.stderr)
        h = hub.hits[0]
        self.assertNotIn("actions", h["headers"]); self.assertNotIn("attach", h["headers"])
        self.assertEqual(h["body"], msg)                                          # literal, including the leading @ and the quotes
        self.assertNotIn("FILE-CONTENT", h["body"])

    def test_literal_backslash_n_and_quote_in_a_title_stay_inert(self):
        hub, ha = self.stub(200), self.stub(200)
        title = 'a\\nActions: view "b'
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "info", title, "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(hub.hits[0]["headers"]["title"], title); self.assertNotIn("actions", hub.hits[0]["headers"])

    def test_non_ascii_title_is_rfc2047_encoded(self):
        hub, ha = self.stub(200), self.stub(200)
        self.run_notify(self.env(hub.url, ha.url), "--channel", "info", "Weekly hour — 11-08", "m")
        t = hub.hits[0]["headers"]["title"]
        self.assertTrue(t.startswith("=?UTF-8?B?") and t.endswith("?="), t)
        self.assertEqual(base64.b64decode(t[len("=?UTF-8?B?"):-2]).decode(), "Weekly hour — 11-08")

    def test_token_and_message_never_on_argv(self):
        log = os.path.join(self.d, "curl-argv.txt")
        real = shutil.which("curl")
        c = os.path.join(self.bin, "curl")
        open(c, "w").write('#!/bin/sh\nprintf "%%s\\n" "$@" >> %s\nexec %s "$@"\n' % (log, real)); os.chmod(c, 0o755)
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "asks", "TITLE-MARK", "BODY-MARK")
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = open(log).read()
        self.assertEqual(argv.split(), ["-K", "-"])
        for s in (FAKE_TOKEN, "TITLE-MARK", "BODY-MARK"): self.assertNotIn(s, argv)

    # --- failure handling
    def test_retry_once_then_success_stays_on_the_hub(self):
        hub, ha = self.stub(503, 200), self.stub(200)
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "info", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (2, 0))

    def test_anything_but_200_twice_falls_back_to_ha_once(self):
        for code in (202, 403, 429, 500):
            hub, ha = self.stub(code), self.stub(200)
            r = self.run_notify(self.env(hub.url, ha.url), "--channel", "info", "t", "m", "https://board.infra.example/")
            self.assertEqual(r.returncode, 0, (code, r.stderr))
            self.assertEqual((len(hub.hits), len(ha.hits)), (2, 1), code)         # 2 hub attempts, then exactly one HA push
            self.assertIn("hub answered %d" % code, r.stderr)
            self.assertIn("HA fallback", r.stdout)
            f = ha.hits[0]
            self.assertEqual(f["path"], "/api/services/notify/mobile_app_owner_phone")   # the hard-coded single target
            self.assertEqual(f["headers"]["authorization"], "Bearer " + HA_TOKEN)

    def test_hub_down_falls_back_without_hanging(self):
        ha = self.stub(200)
        r = self.run_notify(self.env(dead_url(), ha.url), "--channel", "asks", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hub unreachable", r.stderr); self.assertEqual(len(ha.hits), 1)

    def test_no_publisher_token_falls_back_and_does_not_touch_the_hub(self):
        hub, ha = self.stub(200), self.stub(200)
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN"); e.pop("NTFY_URL")   # fake kubectl exits 1: Secret not applied yet
        r = self.run_notify(e, "--channel", "info", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 1)); self.assertIn("no publisher token", r.stderr)

    def test_a_forbidden_token_read_logs_the_hint_never_the_raw_kubectl_text(self):
        hub, ha = self.stub(200), self.stub(200)
        k = os.path.join(self.bin, "kubectl")
        line = 'Error from server (Forbidden): secrets "pub-notify-token" is forbidden: User "system:serviceaccount:agents:agent-headless" cannot get resource "secrets" in API group "" in the namespace "notify-hub" RAW-MARK'
        with open(k, "w") as f: f.write("#!/bin/sh\necho '%s' >&2\nexit 1\n" % line)
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN"); e.pop("NTFY_URL")
        r = self.run_notify(e, "--channel", "info", "t", "m")
        self.assertEqual((r.returncode, len(ha.hits)), (0, 1), r.stderr)
        log = open(self.fallback_log(), encoding="utf-8").read()
        self.assertIn("no publisher token", log); self.assertIn("rbac: forbidden get secrets -n notify-hub", log)
        self.assertNotIn("RAW-MARK", log + r.stdout + r.stderr)

    def test_a_moved_hub_or_ha_never_gets_a_real_token(self):
        hub, ha = self.stub(200), self.stub(200)
        klog = self.record_kubectl()
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN")                   # hub moved, no fake token: no kubectl read
        r = self.run_notify(e, "--channel", "info", "t", "m")
        self.assertIn("no publisher token", r.stderr); self.assertEqual(hub.hits, [])
        self.assertFalse(os.path.exists(klog))
        e = self.env("http://203.0.113.1:8080", ha.url)                           # not loopback, even with a fake token
        r = self.run_notify(e, "--channel", "info", "t", "m")
        self.assertIn("no publisher token", r.stderr)
        for bad in (dict(NOTIFY_HA_URL="http://203.0.113.1:8123"), dict(NOTIFY_HA_URL=ha.url, NOTIFY_HA_TOKEN="")):
            hits = len(ha.hits)
            r = self.run_notify(self.env(hub.url, ha.url, **bad), "--channel", "alerts", "t", "m")
            self.assertEqual(r.returncode, 1, bad); self.assertIn("needs a loopback URL", r.stderr)
            self.assertEqual(len(ha.hits), hits)
        self.assertFalse(os.path.exists(klog))

    def test_proxy_variables_are_ignored_on_both_paths(self):
        hub, ha = self.stub(200), self.stub(200)
        proxy = dict(http_proxy="http://127.0.0.1:9", all_proxy="http://127.0.0.1:9")
        self.assertEqual(self.run_notify(self.env(hub.url, ha.url, **proxy), "--channel", "info", "t", "m").returncode, 0)
        self.assertEqual(self.run_notify(self.env(hub.url, ha.url, **proxy), "--channel", "alerts", "t", "m").returncode, 0)
        self.assertEqual((len(hub.hits), len(ha.hits)), (1, 1))

    def test_both_paths_failing_exits_1_and_does_not_count(self):
        hub, ha = self.stub(500), self.stub(500)
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "info", "t", "m")
        self.assertEqual(r.returncode, 1); self.assertIn("HA returned 500", r.stderr); self.assertEqual(self.count(), 0)

    def test_flag_back_to_ha(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_notify(self.env(hub.url, ha.url, NOTIFY_HUB="off"), "--channel", "info", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 1))

    def test_flag_file_sends_every_caller_to_ha_without_a_token_read(self):
        hub, ha = self.stub(200), self.stub(200)
        klog = self.record_kubectl()
        open(os.path.join(self.d, "notify-ha-only"), "w").close()
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN")
        r = self.run_notify(e, "--channel", "asks", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 1))
        self.assertIn("(HA, notify-ha-only)", r.stdout)
        self.assertFalse(os.path.exists(klog))
        self.assertFalse(os.path.exists(self.fallback_log()))                     # chosen, not a failure
        self.assertEqual(self.count(), 1)

    def test_removing_the_flag_file_returns_to_the_hub(self):
        hub, ha = self.stub(200), self.stub(200)
        flag = os.path.join(self.d, "notify-ha-only")
        open(flag, "w").close(); os.remove(flag)
        self.run_notify(self.env(hub.url, ha.url), "t", "m")
        self.assertEqual((len(hub.hits), len(ha.hits)), (1, 0))

    # --- the fallback log
    def test_each_fallback_adds_one_log_line_naming_topic_and_reason(self):
        hub, ha = self.stub(403), self.stub(200)
        e = self.env(hub.url, ha.url)
        for _ in (1, 2): self.run_notify(e, "--channel", "asks", "t", "m")
        lines = open(self.fallback_log(), encoding="utf-8").read().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r"^\S+ rc=1 asks hub answered 403$")
        self.assertNotIn(FAKE_TOKEN, "".join(lines))

    def test_a_hub_send_writes_no_fallback_line(self):
        hub, ha = self.stub(200), self.stub(200)
        self.run_notify(self.env(hub.url, ha.url), "t", "m")
        self.assertFalse(os.path.exists(self.fallback_log()))

    # --- alerts stay on the HA push until WireGuard is always on
    def test_alerts_never_reach_the_hub_and_read_no_hub_token(self):
        hub, ha = self.stub(200), self.stub(200)
        klog = self.record_kubectl()
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN")
        r = self.run_notify(e, "--channel", "alerts", "t", "m", "https://board.infra.example/")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(hub.hits, [])                                            # the stub saw zero requests
        self.assertEqual(len(ha.hits), 1)
        self.assertEqual(ha.hits[0]["path"], "/api/services/notify/mobile_app_owner_phone")
        self.assertEqual(json.loads(ha.hits[0]["body"])["data"], {"clickAction": "https://board.infra.example/", "channel": "alerts"})
        self.assertIn("(HA, alerts stay on HA)", r.stdout)
        self.assertFalse(os.path.exists(klog))
        self.assertFalse(os.path.exists(self.fallback_log()))

    def test_alerts_with_ha_down_exit_1_and_still_never_try_the_hub(self):
        hub, ha = self.stub(200), self.stub(500)
        r = self.run_notify(self.env(hub.url, ha.url), "--channel", "alerts", "t", "m")
        self.assertEqual(r.returncode, 1); self.assertIn("HA returned 500", r.stderr)
        self.assertEqual(hub.hits, [])

    def test_alerts_dry_run_plans_no_hub_request(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_notify(self.env(hub.url, ha.url), "--dry-run", "--channel", "alerts", "t", "m")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hub plan: none", r.stderr); self.assertNotIn("POST", r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 0))

    # --- login-token: no fallback, in code
    def test_notify_cannot_name_login_token(self):
        hub, ha = self.stub(200), self.stub(200)
        self.assertEqual(self.run_notify(self.env(hub.url, ha.url), "--channel", "login-token", "t", "m").returncode, 2)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 0))

    def test_only_return_1_from_the_helper_takes_the_fallback(self):
        for rc in (2, 4):
            hub, ha = self.stub(200), self.stub(200)
            root = os.path.join(self.d, "copy%d" % rc)
            shutil.copytree(os.path.join(REPO, "agents/lib"), os.path.join(root, "agents/lib"))
            os.mkdir(os.path.join(root, "agents/bin")); shutil.copy(NOTIFY, os.path.join(root, "agents/bin/notify"))
            with open(os.path.join(root, "agents/lib/ntfy_publish.sh"), "a") as f:
                f.write('ntfy_publish() { echo "hub answered 500" >&2; return %d; }\n' % rc)
            r = subprocess.run([os.path.join(root, "agents/bin/notify"), "t", "m"], env=self.env(hub.url, ha.url), capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 1, rc); self.assertIn("no fallback", r.stderr)
            self.assertEqual(ha.hits, []); self.assertEqual(self.count(), 0)
            self.assertFalse(os.path.exists(self.fallback_log()))

    # --- kept behaviour
    def test_over_budget_defers_without_any_request_alerts_exempt(self):
        hub, ha = self.stub(200), self.stub(200)
        e = self.env(hub.url, ha.url, PUSH_BUDGET="0")
        r = self.run_notify(e, "--channel", "info", "ttl", "msg")
        self.assertEqual(r.returncode, 0); self.assertIn("over the daily budget", r.stdout)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 0))
        self.assertIn("ttl — msg", open(os.path.join(self.d, "push-deferred.md"), encoding="utf-8").read())
        r = self.run_notify(e, "--channel", "alerts", "t2", "m2")
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 1)); self.assertEqual(self.count(), 0)    # exempt and not counted

    def test_url_allow_list_still_refuses(self):
        hub, ha = self.stub(200), self.stub(200)
        for u in ("http://claude.ai/x", "https://evil.example/x", "https://claude.ai:8443/x", "https://u@claude.ai/x"):
            r = self.run_notify(self.env(hub.url, ha.url), "t", "m", u)
            self.assertEqual(r.returncode, 2, u)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 0))

    def test_dry_run_reads_no_token_and_makes_no_request(self):
        hub, ha = self.stub(200), self.stub(200)
        e = self.env(hub.url, ha.url); e.pop("NTFY_TEST_TOKEN"); e.pop("NOTIFY_HA_TOKEN")
        r = self.run_notify(e, "--dry-run", "--channel", "asks", "T", "M", "https://board.infra.example/")
        self.assertEqual(r.returncode, 0, r.stderr)
        b = json.loads(r.stdout)
        self.assertEqual((b["title"], b["message"], b["data"]), ("T", "M", {"clickAction": "https://board.infra.example/", "channel": "asks"}))
        self.assertIn("/asks priority=4", r.stderr); self.assertNotIn("fake kubectl", r.stderr)
        self.assertEqual((len(hub.hits), len(ha.hits)), (0, 0))

    # --- the shared helper
    def helper(self, hub, *args):
        e = self.env(hub.url, "http://127.0.0.1:9")
        return subprocess.run(["bash", "-c", '. "$1"; shift; ntfy_publish "$@"', "x", LIB, *args], env=e, capture_output=True, text=True, timeout=60)

    def test_helper_forces_cache_no_for_login_token_only(self):
        hub = self.stub(200)
        self.assertEqual(self.helper(hub, "login-token", "t", "m", "https://claude.ai/x", "4", "0").returncode, 0)
        self.assertEqual(hub.hits[0]["headers"].get("cache"), "no")               # forced even though the caller said 0
        self.assertEqual(self.helper(hub, "info", "t", "m", "", "3", "0").returncode, 0)
        self.assertNotIn("cache", hub.hits[1]["headers"])
        self.assertEqual(self.helper(hub, "info", "t", "m", "", "3", "1").returncode, 0)
        self.assertEqual(hub.hits[2]["headers"].get("cache"), "no")               # a caller may ask for it on any topic

    def test_helper_login_token_failure_returns_4_never_1(self):
        hub = self.stub(500)
        r = self.helper(hub, "login-token", "t", "m", "https://claude.ai/x", "4", "0")
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(hub.hits), 2); self.assertEqual(hub.hits[1]["headers"].get("cache"), "no")
        self.assertEqual(self.helper(self.stub(500), "login", "t", "m").returncode, 1)   # a sibling topic keeps the fallback

    def test_helper_login_token_with_no_credential_returns_4(self):
        hub = self.stub(200)
        e = self.env(hub.url, "http://127.0.0.1:9"); e.pop("NTFY_TEST_TOKEN")
        r = subprocess.run(["bash", "-c", '. "$1"; shift; ntfy_publish "$@"', "x", LIB, "login-token", "t", "m"], env=e, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 4); self.assertEqual(hub.hits, [])

    def test_helper_login_token_refused_click_or_priority_returns_4(self):
        hub = self.stub(200)
        self.assertEqual(self.helper(hub, "login-token", "t", "m", "http://x/y").returncode, 4)
        self.assertEqual(self.helper(hub, "login-token", "t", "m", "", "9").returncode, 4)
        self.assertEqual(hub.hits, [])

    def test_helper_rejects_bad_input_before_any_request(self):
        hub = self.stub(200)
        for a in (("Bad Topic", "t", "m"), ("info", "t", "m", "http://x/y"), ("info", "t", "m", "", "9")):
            self.assertEqual(self.helper(hub, *a).returncode, 2, a)
        self.assertEqual(hub.hits, [])

    def test_helper_never_names_actions_or_attach_as_a_header(self):
        src = open(LIB).read()
        hdrs = [l for l in src.splitlines() if "header =" in l]
        self.assertTrue(hdrs)
        for l in hdrs:
            self.assertNotRegex(l, r"(?i)(actions|attach|filename|x-)")

    def test_push_shim_dry_run_matches_notify(self):
        a = subprocess.run([os.path.join(REPO, "agents/bin/push"), "--dry-run", "t", "m"], capture_output=True, text=True)
        b = subprocess.run([NOTIFY, "--dry-run", "t", "m"], capture_output=True, text=True)
        self.assertEqual(a.stdout, b.stdout)


if __name__ == "__main__":
    unittest.main()
