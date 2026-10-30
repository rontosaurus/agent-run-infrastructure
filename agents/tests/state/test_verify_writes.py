"""verify's mutation filter (WRITES) - R3 #17: a tool's options may sit between its name and the verb.
python3 -B agents/tests/state/test_verify_writes.py

Before: the verb had to follow the tool name directly, so `kubectl -n media rollout restart`, `kubectl -n x delete`, `git -C <path> reset|checkout|push`,
`systemctl --user restart` and `helm -n x upgrade` all got through an UNROLED verify (the filter is the only gate an attended caller has). The filter is
exercised on its own and end to end through verify (nothing mutating may run; a harmless read still does)."""
import importlib.util, os, re, subprocess, sys, tempfile, time, unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VERIFY = ROOT / "agents/bin/verify"


def load():
    loader = SourceFileLoader("verify_writes_under_test", str(VERIFY))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(mod)
    return mod


V = load()

REFUSED = [
    # the five the review named, options between tool and verb
    "kubectl -n media rollout restart deploy/jellyfin", "kubectl -n x delete pod y", "git -C /home/agent/framework reset --hard HEAD~1",
    "git -C /home/agent/framework checkout main", "git -C /home/agent/framework push origin main", "systemctl --user restart foo.service",
    "helm -n x upgrade r ./chart",
    # more of the same shape
    "kubectl --namespace media scale deploy/x --replicas=0", "kubectl --namespace=media patch cm c -p '{}'", "kubectl --context k3s -n x apply -f y.yaml",
    "kubectl -A delete pod x", "kubectl -n x --request-timeout=5s annotate pod p a=b", "kubectl -n x -o json label pod p a=b", "kubectl --kubeconfig /x/y edit cm c",
    "kubectl -n x cordon node1", "kubectl -n x drain node1", "kubectl -n x taint node1 a=b:NoSchedule", "kubectl -n x set image deploy/d c=i", "kubectl -n x create job j --image=i",
    "git -C /x commit -m m", "git -c user.name=a commit -m m", "git --no-pager push", "git -C /x -c a=b rebase main", "git -C /x merge b", "git -C /x stash", "git -C /x clean -fd",
    "git -C /x tag v1", "git -C /x rm f", "git -C /x mv a b", "git -C /x add f", "git -C /x switch b",
    "systemctl --user stop foo", "systemctl --user --now enable foo", "systemctl -H host restart foo", "systemctl --system daemon-reload", "systemctl --user mask foo",
    "helm --namespace x install r c", "helm -n x --kube-context k uninstall r", "helm --kubeconfig /x rollback r 1", "helm -n x delete r",
    # the old adjacent forms still refuse, and a verb after a pipe/semicolon-free chain
    "kubectl delete pod x", "kubectl rollout restart deploy/x", "git push", "systemctl restart foo", "helm upgrade r c", "echo hi && kubectl -n x delete pod y",
]
REFUSED_R4 = [
    # #25: verbs the first cut missed
    "kubectl run x --image=i", "kubectl -n x replace -f y.yaml", "kubectl -n x expose deploy d --port=80", "kubectl -n x autoscale deploy d --max=3", "kubectl uncordon n1",
    "kubectl -n x debug pod/p --image=busybox", "kubectl --context k -n x run t --rm -it --image=i -- sh",
    "git pull", "git -C /x pull --ff-only", "git -C /x restore f", "git -C /x cherry-pick abc", "git -C /x revert HEAD", "git -C /x apply p.diff", "git -C /x am p.mbox",
    "git -C /x worktree add ../w", "git -C /x worktree remove w", "git -C /x update-ref -d refs/heads/b", "git -C /x config user.name x", "git config --global x y",
    "git -C /x branch -D old", "git branch -d old", "git -C /x branch -m a b", "git branch -M b", "git -C /x branch -f b abc", "git branch -c a b", "git branch -u origin/main", "git branch --delete old",
    "git branch --move a b", "git branch --set-upstream-to=origin/main", "git branch --force b",
    "systemctl kill foo", "systemctl --user try-restart foo", "systemctl reload-or-restart foo", "systemctl isolate rescue.target", "systemctl edit foo", "systemctl set-property foo CPUQuota=50%",
    "systemctl --user kill -s HUP foo",
    # #26 (the no-sends rule class - a re-verify must never re-send): every way curl / wget / httpie / a mailer sends
    "curl --request POST https://x/y", "curl --request=PUT https://x/y", "curl -X POST https://x/y", "curl -XPOST https://x/y", "curl -X delete https://x/y", "curl --request DELETE https://x",
    "curl -d'a=b' https://x/y", "curl -d@file https://x/y", "curl -sd a=b https://x/y", "curl -sSd @f https://x/y", "curl -d a=b https://x/y", "curl -sS -H 'x: y' -d x https://x/y",
    "curl --json '{}' https://x/y", "curl -F a=b https://x/y", "curl -sF a=@f https://x/y", "curl --form a=b https://x/y", "curl -T f https://x/y", "curl --upload-file f https://x/y",
    "curl --data-binary @f https://x/y", "curl --data-raw x https://x/y", "curl --data-urlencode a=b https://x/y", "curl --form-string a=b https://x/y",
    "wget --post-data=x https://x/y", "wget --post-data x https://x/y", "wget --post-file f https://x/y", "wget --method=POST https://x/y", "wget --method PUT https://x/y",
    "wget --body-data=x https://x/y", "wget --body-file=f https://x/y",
    "http POST https://x/y a=b", "http --json PUT https://x/y", "http -v PATCH https://x/y", "http DELETE https://x/y", "xh POST https://x/y a=b", "xh --json PUT https://x", "https POST x/y",
    "mail -s subject a@b", "echo hi | mail -s s a@b", "echo hi; mail a@b", "sudo mail a@b", "/usr/bin/mail a@b", "xargs mail a@b", "mailx -s s a@b", "sendmail -t", "echo x | sendmail a@b",
    "msmtp a@b", "echo x | msmtp -a acct a@b", "mosquitto_pub -t t -m m", "mosquitto_pub -h h -t t -m m",
]
HARMLESS_R4 = [
    "curl -s https://x/y", "curl -sS -o /dev/null -w '%{http_code}' https://x/y", "curl -I https://x/y", "curl -X GET https://x/y", "curl --request GET https://x/y",
    "curl -sk -o /dev/null -D - --resolve romm.infra.example:443:192.0.2.10 https://romm.infra.example/rom/9748/ejs",    # the psx row 4 that -D used to get refused as -d
    "curl -L -f --max-time 5 https://x/y", "curl -sSL -H 'accept: x' https://x/y", "curl -s -u user:pass https://x/y", "curl http://localhost:8080/api/v2/torrents/info",
    "wget -qO- https://x/y", "wget --spider https://x/y", "wget --method=GET https://x/y", "http GET https://x/y", "http https://x/y", "xh https://x/y",
    "kubectl -n mail get pods", "grep -c mail /etc/passwd", "ls /var/mail", "cat mailbox.txt", "git log --grep mail", "dig MX example.com", "ls mosquitto",
    "git -C /x branch -a", "git branch -r", "git branch -v", "git branch --list 'init/*'", "git branch --show-current", "git -C /x branch --contains abc", "git branch -vv", "git -C /x branch --merged main",
    "git -C /x log -3", "git -C /x show HEAD:f", "git -C /x ls-files", "git -C /x rev-parse HEAD", "git -C /x diff HEAD~1", "git -C /x blame f", "git -C /x for-each-ref", "git -C /x status",
    "kubectl -n x get pods", "kubectl -n x describe pod p", "kubectl -n x logs p --tail 5", "kubectl -n x top pods", "kubectl auth can-i get pods", "kubectl -n x exec p -- ls",
    "systemctl --user status foo", "systemctl list-units", "systemctl show foo", "systemctl is-enabled foo", "systemctl cat foo", "systemctl --user list-timers",
]
HARMLESS = [
    "kubectl -n x get pods", "kubectl -n x get pods -l app=x --no-headers", "kubectl --namespace media get deploy foo -o jsonpath='{.spec.replicas}'", "kubectl -A get pods",
    "kubectl -n media get cronjob patch-podcasts", "kubectl -n media get cronjob delete-old", "kubectl -n x describe svc s", "kubectl -n x logs deploy/d --tail 5",
    "kubectl -n x get events --sort-by=.lastTimestamp", "kubectl -n x get pods \\| grep -c delete", "kubectl -n x get pods | grep -c delete", "kubectl -n x exec deploy/d -- ls",
    "git -C /home/agent/framework log --oneline -3", "git -C /x status --short", "git --no-pager show HEAD", "git -C /x diff --stat", "git -C /x rev-parse HEAD",
    "git -c core.pager=cat log -1", "systemctl --user status foo", "systemctl --user is-active foo", "systemctl -H host list-units", "helm -n x list", "helm -n x status r",
    "helm --namespace x get values r", "echo restart && ls",
]


class Filter(unittest.TestCase):
    def test_mutating_shapes_with_options_before_the_verb_are_refused(self):
        for cmd in REFUSED:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(V.WRITES.search(cmd), cmd)

    def test_harmless_reads_are_not(self):
        for cmd in HARMLESS:
            with self.subTest(cmd=cmd):
                self.assertIsNone(V.WRITES.search(cmd), (cmd, V.WRITES.search(cmd) and V.WRITES.search(cmd).group(0)))

    def test_r4_missed_verbs_and_senders_are_refused(self):
        for cmd in REFUSED_R4:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(V.WRITES.search(cmd), cmd)

    def test_r4_reads_beside_them_are_not(self):
        for cmd in HARMLESS_R4:
            with self.subTest(cmd=cmd):
                self.assertIsNone(V.WRITES.search(cmd), (cmd, V.WRITES.search(cmd) and V.WRITES.search(cmd).group(0)))

    def test_the_refusal_names_the_match(self):
        self.assertEqual(V.WRITES.search("kubectl -n media rollout restart deploy/j").group(0).strip(), "kubectl -n media rollout")

    def test_a_long_option_run_does_not_blow_up(self):   # the optional option-value is tried both ways: it must stay linear
        t0 = time.monotonic()
        V.WRITES.search("kubectl " + "-a b " * 60 + "get pods"); V.WRITES.search("git " + "--x " * 200 + "log")
        self.assertLess(time.monotonic() - t0, 1.0)


class EndToEnd(unittest.TestCase):
    """through verify itself, as an UNROLED attended caller: the mutating rows are REFUSED and never run; a harmless read runs."""
    def test_unroled_verify_refuses_them_and_runs_the_read(self):
        d = Path(tempfile.mkdtemp(prefix="verify-writes-"))
        bin_, marker = d / "bin", d / "ran"
        bin_.mkdir()
        for tool in ("kubectl", "helm", "systemctl"):
            f = bin_ / tool; f.write_text(f'#!/bin/sh\necho "{tool} $*" >> {marker}\necho ok\n'); f.chmod(0o755)
        rows = [("rollout", "kubectl -n media rollout restart deploy/j"), ("delete", "kubectl -n x delete pod y"), ("reset", "git -C /nonexistent-xyz reset --hard"),
                ("checkout", "git -C /nonexistent-xyz checkout main"), ("push", "git -C /nonexistent-xyz push"), ("restart", "systemctl --user restart foo"),
                ("upgrade", "helm -n x upgrade r c"), ("curl post", "curl --request POST http://127.0.0.1:9/x"), ("curl -d", "curl -d'a=b' http://127.0.0.1:9/x"),
                ("wget post", "wget --post-data=x http://127.0.0.1:9/x"), ("mail", "echo hi | mail -s s a@b"), ("kubectl run", "kubectl run t --image=i"),
                ("git pull", "git -C /nonexistent-xyz pull"), ("harmless", "kubectl -n x get pods")]
        (d / "r.md").write_text("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n" + "".join(f"| {c} | `{cmd.replace('|', chr(92) + '|')}` | ok |\n" for c, cmd in rows))
        home = d / "home"; (home / ".claude/sessions").mkdir(parents=True)
        env = {**os.environ, "AGENTS_REPO": str(d), "AGENT_ROLE": "", "HOME": str(home), "ROLE_GUARD_STATE": str(d / "state"), "PATH": f"{bin_}:{os.environ['PATH']}"}
        r = subprocess.run([sys.executable, str(VERIFY), str(d / "r.md")], capture_output=True, text=True, env=env, cwd=d)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = {l.split("|")[1].strip(): (l.split("|")[2].strip(), l.split("|")[3].strip()) for l in (d / "agents/state/evals/reports/r.verify.md").read_text().splitlines()
               if l.startswith("| ") and not l.startswith("| Claim")}
        for claim, _ in rows[:-1]:
            self.assertEqual(got[claim][0], "REFUSED", (claim, got[claim])); self.assertIn("would write/mutate", got[claim][1])
        self.assertEqual(got["harmless"][0], "PASS")
        self.assertEqual(marker.read_text().splitlines(), ["kubectl -n x get pods"])        # nothing else ran


if __name__ == "__main__":
    unittest.main()
