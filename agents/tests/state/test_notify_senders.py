"""Sender step 2 (50-notify-hub): the in-cluster senders seerr-available-notify and tracker-signup-watch publish through the shared helper.
Everything runs against LOCAL STUB HTTP servers on 127.0.0.1: no real hub, no HA, no phone, no cluster (a fake kubectl is first on PATH).
The sender scripts are the ones in the manifests, extracted and run as they are, with the test hooks of agents/lib/ntfy_publish.sh.
    python3 -m unittest discover -s agents/tests/state -p 'test_notify_senders.py'
"""
import os, re, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
from test_notify_hub import Stub, dead_url, FAKE_TOKEN, LIB, REPO   # noqa: E402

SEERR = os.path.join(REPO, "k8s/monitoring/seerr-available-notify.yaml")
TRACKER = os.path.join(REPO, "k8s/media/tracker-signup-watch.yaml")
NETPOL = os.path.join(REPO, "k8s/notify-hub/networkpolicy.yaml")
TCP_HEADERS = {"host", "connection", "authorization", "title", "priority", "content-length"}


def docs(p):
    import yaml   # imported here, not at module level: only the manifest tests need PyYAML; the rest of the module must still import and run without it
    return [d for d in yaml.safe_load_all(open(p)) if d]
def cronjob(p): return next(d for d in docs(p) if d["kind"] == "CronJob")
def podspec(p): return cronjob(p)["spec"]["jobTemplate"]["spec"]["template"]


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "bin"); os.mkdir(self.bin)
        self.kubectl_log = os.path.join(self.d, "kubectl.log")
        k = os.path.join(self.bin, "kubectl")
        open(k, "w").write("#!/bin/sh\necho called >> '%s'\nexit 1\n" % self.kubectl_log); os.chmod(k, 0o755)
        self.stubs = []

    def tearDown(self):
        for s in self.stubs: s.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def stub(self, *codes):
        s = Stub(codes); self.stubs.append(s); return s

    def env(self, hub, **extra):
        e = dict(os.environ, AGENTS_TEST="1", PATH=self.bin + ":" + os.environ["PATH"], NTFY_URL=hub, NTFY_TEST_TOKEN=FAKE_TOKEN,
                 NTFY_RETRY_SLEEP="0", NTFY_TRANSPORT="tcp", NTFY_HELPER=LIB)
        for k in ("NOTIFY_HUB", "TEST_NOTIFY", "NTFY_TOKEN_FILE"): e.pop(k, None)
        e.update(extra); return e

    def helper(self, env, *args):
        return subprocess.run(["bash", "-c", '. "$1"; shift; ntfy_publish "$@"', "x", LIB, *args], env=env, capture_output=True, text=True, timeout=60)

    # --- the /dev/tcp transport (pods have no curl)
    def test_tcp_transport_sends_the_same_fixed_header_set(self):
        hub = self.stub(200)
        r = self.helper(self.env(hub.url), "media", "⭐ ready", "Dune — now available", "https://jellyseerr.infra.example/movie/1", "3")
        self.assertEqual(r.returncode, 0, r.stderr)
        h = hub.hits[0]
        self.assertEqual(h["path"], "/media")
        self.assertEqual(set(h["headers"]), TCP_HEADERS | {"click"})
        self.assertEqual(h["headers"]["authorization"], "Bearer " + FAKE_TOKEN)
        self.assertTrue(h["headers"]["title"].startswith("=?UTF-8?B?"))
        self.assertEqual(h["body"], "Dune — now available")            # Content-Length counted bytes, not characters

    def test_tcp_hostile_text_cannot_add_headers_or_a_second_request(self):
        hub = self.stub(200)
        title = "x\r\nActions: view, a, https://evil\r\nAttach: https://evil"
        msg = "m\r\n\r\nPOST /alerts HTTP/1.1\r\nContent-Length: 0\r\n\r\n"
        self.assertEqual(self.helper(self.env(hub.url), "tracker", title, msg, "", "4", "1").returncode, 0)
        self.assertEqual(len(hub.hits), 1)
        self.assertEqual(set(hub.hits[0]["headers"]), TCP_HEADERS | {"cache"})
        self.assertEqual(hub.hits[0]["body"], msg)

    def test_tcp_retry_once_then_return_1(self):
        hub = self.stub(500)
        r = self.helper(self.env(hub.url), "media", "t", "m")
        self.assertEqual(r.returncode, 1); self.assertEqual(len(hub.hits), 2); self.assertIn("hub answered 500", r.stderr)

    def test_tcp_dead_hub_returns_1_quickly(self):
        r = self.helper(self.env(dead_url()), "media", "t", "m")
        self.assertEqual(r.returncode, 1); self.assertIn("hub unreachable", r.stderr)

    def test_tcp_login_token_still_forces_cache_no(self):
        hub = self.stub(200)
        self.assertEqual(self.helper(self.env(hub.url), "login-token", "t", "m", "https://claude.ai/x", "4", "0").returncode, 0)
        self.assertEqual(hub.hits[0]["headers"].get("cache"), "no")

    # --- token from the pod's own mounted Secret
    def tok(self, env):
        return subprocess.run(["bash", "-c", '. "$1"; ntfy_token', "x", LIB], env=env, capture_output=True, text=True, timeout=30)

    def test_token_file_is_read_and_kubectl_never_called(self):
        f = os.path.join(self.d, "token"); open(f, "w").write(FAKE_TOKEN + "\n")
        e = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], NTFY_TOKEN_FILE=f); e.pop("AGENTS_TEST", None)
        r = self.tok(e)
        self.assertEqual((r.returncode, r.stdout), (0, FAKE_TOKEN))
        self.assertFalse(os.path.exists(self.kubectl_log))

    def test_missing_or_malformed_token_file_fails_without_kubectl(self):
        bad = os.path.join(self.d, "bad"); open(bad, "w").write("not-a-token")
        for f in (bad, os.path.join(self.d, "absent")):
            e = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], NTFY_TOKEN_FILE=f); e.pop("AGENTS_TEST", None)
            r = self.tok(e)
            self.assertEqual((r.returncode, r.stdout), (1, ""), f)
        self.assertFalse(os.path.exists(self.kubectl_log))

    def test_a_moved_hub_never_gets_the_mounted_token(self):
        f = os.path.join(self.d, "token"); open(f, "w").write("tk_" + "B" * 29)
        hub = self.stub(200)
        e = self.env(hub.url, NTFY_TOKEN_FILE=f); e.pop("NTFY_TEST_TOKEN")
        self.assertEqual(self.helper(e, "media", "t", "m").returncode, 1); self.assertEqual(hub.hits, [])

    # --- the seerr sender, run as the manifest carries it
    def run_seerr(self, env):
        code = podspec(SEERR)["spec"]["containers"][0]["args"][0]
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)

    def test_seerr_test_mode_publishes_once_to_media_and_never_touches_ha(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_seerr(self.env(hub.url, SEERR_KEY="k", HA_TOKEN="h", HA_BASE=ha.url, SEERR_BASE=dead_url(), TEST_NOTIFY="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([x["path"] for x in hub.hits], ["/media"]); self.assertEqual(hub.hits[0]["headers"]["priority"], "3")
        self.assertEqual(ha.hits, [])

    def test_seerr_test_mode_with_hub_down_exits_3_and_takes_no_ha_push(self):
        ha = self.stub(200)
        r = self.run_seerr(self.env(dead_url(), SEERR_KEY="k", HA_TOKEN="h", HA_BASE=ha.url, SEERR_BASE=dead_url(), TEST_NOTIFY="1"))
        self.assertEqual(r.returncode, 3); self.assertEqual(ha.hits, [])

    # --- the tracker sender, run as the manifest carries it (TEST_NOTIFY returns before any tracker fetch)
    def run_tracker(self, env):
        code = next(d for d in docs(TRACKER) if d["kind"] == "ConfigMap")["data"]["watch.py"]
        p = os.path.join(self.d, "watch.py"); open(p, "w").write(code)
        return subprocess.run([sys.executable, p], env=env, capture_output=True, text=True, timeout=60)

    def tenv(self, hub, ha, **x):
        return self.env(hub, HA_TOKEN="h", HA_BASE=ha, STATE_PATH=os.path.join(self.d, "s.json"), TEST_NOTIFY="1", **x)

    def test_tracker_card_stays_on_ha_and_the_phone_leg_goes_to_the_hub(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_tracker(self.tenv(hub.url, ha.url))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([x["path"] for x in ha.hits], ["/api/services/persistent_notification/create"])
        self.assertEqual([x["path"] for x in hub.hits], ["/tracker"]); self.assertEqual(hub.hits[0]["headers"]["priority"], "4")

    def test_tracker_hub_failure_takes_the_owner_device_push(self):
        hub, ha = self.stub(500), self.stub(200)
        r = self.run_tracker(self.tenv(hub.url, ha.url))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(len(hub.hits), 2)
        self.assertEqual([x["path"] for x in ha.hits], ["/api/services/persistent_notification/create", "/api/services/notify/mobile_app_owner_phone"])

    def test_tracker_flag_back_to_ha_makes_no_hub_request(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_tracker(self.tenv(hub.url, ha.url, NOTIFY_HUB="off"))
        self.assertEqual(r.returncode, 0); self.assertEqual(hub.hits, []); self.assertEqual(len(ha.hits), 2)

    def test_tracker_without_the_helper_falls_back(self):
        hub, ha = self.stub(200), self.stub(200)
        r = self.run_tracker(self.tenv(hub.url, ha.url, NTFY_HELPER=os.path.join(self.d, "absent.sh")))
        self.assertEqual(r.returncode, 0); self.assertEqual(hub.hits, []); self.assertEqual(len(ha.hits), 2)

    # --- manifests, policy and the one-source rule
    def test_netpol_admits_exactly_the_two_sender_pods_on_8080(self):
        pol = next(d for d in docs(NETPOL) if d["metadata"]["name"] == "ntfy")
        rule = pol["spec"]["ingress"][1]
        self.assertEqual(rule["ports"], [{"protocol": "TCP", "port": 8080}])
        got = {(f["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"], f["podSelector"]["matchLabels"]["app.kubernetes.io/name"]) for f in rule["from"]}
        want = {(cronjob(p)["metadata"]["namespace"], podspec(p)["metadata"]["labels"]["app.kubernetes.io/name"]) for p in (SEERR, TRACKER)}
        self.assertEqual(got, want)
        self.assertEqual(pol["spec"]["egress"], [])

    def test_senders_mount_the_helper_and_their_own_token_optionally(self):
        script = open(os.path.join(REPO, "k8s/notify-hub/publisher-token.sh")).read()
        for p, secret in ((SEERR, "ntfy-pub-seerr"), (TRACKER, "ntfy-pub-tracker")):
            vols = {v["name"]: v for v in podspec(p)["spec"]["volumes"]}
            self.assertEqual(vols["ntfy-helper"]["configMap"], {"name": "ntfy-publish-helper", "optional": True})
            self.assertEqual(vols["ntfy-token"]["secret"]["secretName"], secret); self.assertTrue(vols["ntfy-token"]["secret"]["optional"])
            self.assertIn("name=" + secret, script.replace(" ", "").replace(";", "\n").replace("name=", "\nname="))
            mounts = {m["name"]: m for m in podspec(p)["spec"]["containers"][0]["volumeMounts"]}
            self.assertTrue(mounts["ntfy-helper"]["readOnly"] and mounts["ntfy-token"]["readOnly"])

    def test_one_source_for_the_helper(self):
        cm = open(os.path.join(REPO, "k8s/notify-hub/helper-configmap.sh")).read()
        self.assertIn('src="$here/../../agents/lib/ntfy_publish.sh"', cm)
        for root, _, files in os.walk(os.path.join(REPO, "k8s")):   # no committed second copy of the publish logic
            for f in files:
                self.assertNotIn("_ntfy_once", open(os.path.join(root, f), errors="replace").read(), f)
        for p in (SEERR, open(TRACKER).name):
            self.assertNotRegex(open(p).read(), r"(?i)\bActions:|\bAttach:")


if __name__ == "__main__":
    unittest.main()
