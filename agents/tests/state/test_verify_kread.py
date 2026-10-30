"""verify's kubectl -> kread rewrite for ROLED callers (overmind review 13, 2026-10-28 - the merge wall), and the `caller:` header.
python3 -B agents/tests/state/test_verify_kread.py      (or: python3 -m unittest discover -s agents/tests/state -v)

Three layers: (1) the translator on a corpus - what is rewritten, what is left alone; (2) the property that matters: everything it rewrites is
accepted by the REAL agents/bin/kread (run against a fake kubectl), and the kread facts it relies on are the file's own; (3) verify end to
end - a roled run translates a get row and PASSes it, leaves jsonpath/exec rows REFUSED, shows `via kread: ...` in the record; an unroled run
is untouched. Nothing here reaches the cluster: kubectl and kread are fakes on PATH / under a temp AGENTS_REPO."""
import importlib.util, os, re, shlex, shutil, stat, subprocess, sys, tempfile, unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VERIFY = ROOT / "agents/bin/verify"
KREAD = ROOT / "agents/bin/kread"


def load():
    loader = SourceFileLoader("verify_under_test", str(VERIFY))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(mod)
    return mod


V = load()
K = "/home/agent/framework/agents/bin/kread"       # any absolute path: the translator only quotes and places it


def tr(cmd):
    t = V.kubectl_to_kread(cmd, K)
    return t[1] if t else None


POSITIVE = {
    "kubectl -n media get pods": "agents/bin/kread get pods -n media",
    "kubectl get pods -n media -o wide": "agents/bin/kread get pods -n media --wide",
    "kubectl --namespace media get po -l app=x": "agents/bin/kread get po -n media -l app=x",
    "kubectl --namespace=media get svc traefik": "agents/bin/kread get svc traefik -n media",
    "kubectl get nodes -owide": "agents/bin/kread get nodes --wide",
    "kubectl get nodes --output wide": "agents/bin/kread get nodes --wide",
    "kubectl -A get pods | grep -c Running": "agents/bin/kread get pods -A | grep -c Running",
    "kubectl get pods --all-namespaces | head -3": "agents/bin/kread get pods -A | head -3",
    "kubectl -n media get networkpolicy --no-headers 2>/dev/null | wc -l": "agents/bin/kread get networkpolicy -n media | grep -vE <header/notice lines> | wc -l",
    "kubectl -n kube-system get pods -l app.kubernetes.io/name=traefik --no-headers | grep -c '1/1 *Running'":
        "agents/bin/kread get pods -n kube-system -l app.kubernetes.io/name=traefik | grep -vE <header/notice lines> | grep -c '1/1 *Running'",
    "kubectl -n media get cronjob job-watch 2>&1 | grep -c NotFound": "agents/bin/kread get cronjob job-watch -n media | grep -c NotFound",
    "kubectl describe svc foo -n media | grep -i port": "agents/bin/kread describe svc foo -n media | grep -i port",
    "kubectl get events -n media | tail -5": "agents/bin/kread get events -n media | tail -5",
    "kubectl get pvc -n photos | grep -c Bound": "agents/bin/kread get pvc -n photos | grep -c Bound",
    "kubectl -n media get pods | grep -E 'a|b' | wc -l": "agents/bin/kread get pods -n media | grep -E 'a|b' | wc -l",    # a quoted `|` is not a pipe
    "kubectl -n media logs job/restore-check --tail=20": "agents/bin/kread logs job/restore-check -n media --tail 20",
    "kubectl -n media logs job/x --tail 5 --since 30m -c c1 --previous | grep -c x": "agents/bin/kread logs job/x -n media --tail 5 --since 30m -c c1 --previous | grep -c x",
    "kubectl -n m logs mypod --tail 10": "agents/bin/kread logs mypod -n m --tail 10",
    "kubectl -n m logs -p deploy/d --container=c --tail=500": "agents/bin/kread logs deploy/d -n m --tail 500 -c c --previous",
}

NEGATIVE = [
    # output forms kread cannot give
    "kubectl -n games get deploy romm -o jsonpath='{.spec.suspend}'", "kubectl -n games get deploy romm -o jsonpath={.spec.suspend}",
    "kubectl -n x get pods -o json", "kubectl -n x get pods -o yaml", "kubectl -n x get pods -o name", "kubectl -n x get pods -o custom-columns=A:.metadata.name",
    "kubectl -n x get pods --template '{{.}}'", "kubectl get --raw /healthz", "kubectl -n x get pods -o go-template='{{.}}'", "kubectl -n x get pods --show-labels",
    # other verbs
    "kubectl -n x exec deploy/a -- ls", "kubectl diff -f x.yaml", "kubectl apply -f x.yaml", "kubectl -n x delete pod a", "kubectl -n x top pods",
    "kubectl -n x port-forward svc/a 80:80", "kubectl -n x rollout status deploy/a", "kubectl version", "kubectl config view", "kubectl auth can-i get pods",
    # resources kread does not list
    "kubectl -n x get secret foo", "kubectl -n x get secrets", "kubectl -n x get cm foo", "kubectl -n x get configmap foo", "kubectl -n games get ingressroute",
    "kubectl -n x get deploy,pvc", "kubectl -n x get pod/foo", "kubectl -n x get pods.v1", "kubectl -n x get Pods", "kubectl -n x get crd", "kubectl -n x get sa",
    "kubectl -n x get", "kubectl",
    # kread's describe rule: a workload kind prints env values
    "kubectl -n x describe pod foo", "kubectl -n x describe deploy foo", "kubectl -n x describe job foo", "kubectl -n x describe cj foo",
    "kubectl -n x describe sts foo", "kubectl describe svc foo -A", "kubectl -n x describe svc foo --no-headers", "kubectl -n x describe svc foo -o wide",
    # logs: --tail 1..500 is required (kubectl's default is the whole log; kread's is 200 lines - a smaller window can turn "0 matches" into a false PASS)
    "kubectl -n kube-system logs deploy/traefik | grep -c 'Found different TLS options'", "kubectl -n x logs job/a --since 30m", "kubectl -n x logs job/a --tail 501",
    "kubectl -n x logs job/a --tail 0", "kubectl -n x logs job/a --tail=abc", "kubectl -n x logs job/a --tail 5 --since 5d", "kubectl -A logs job/a --tail 5",
    "kubectl -n x logs -l app=x --tail 5", "kubectl -n x logs a b --tail 5", "kubectl -n x logs sts/a --tail 5", "kubectl -n x logs pod/a --tail 5",
    "kubectl -n x logs cronjob/a --tail 5", "kubectl -n x logs job/a --tail 5 --no-headers", "kubectl -n x logs job/a --tail 5 -o wide",
    # shapes kread would refuse or kubectl itself would
    "kubectl get pod foo -A", "kubectl -n a -A get pods", "kubectl -n a -n b get pods", "kubectl -n x get pod foo -l app=x", "kubectl get pods -l 'app in (a,b)'",
    "kubectl get pods -l '!x'", "kubectl get pods -n 'a b'", "kubectl get pods foo bar", "kubectl get pods -n", "kubectl get pods -l", "kubectl get pods -A -A",
    # flags that move the cluster, user or output
    "kubectl get pods --context foo", "kubectl get pods --kubeconfig /x", "kubectl get pods --server https://x", "kubectl get pods -s x", "kubectl get pods --as root",
    "kubectl get pods -v 9", "kubectl get pods -w", "kubectl get pods --watch", "kubectl get pods --field-selector status.phase=Running", "kubectl get pods --sort-by x",
    "kubectl get pods -f x.yaml", "kubectl get pods -nmedia", "kubectl get pods --namespace",
    # shell structure
    "kubectl -n x get pods; rm y", "kubectl -n x get pods && echo hi", "kubectl -n x get pods || true", "kubectl -n x get pods $(id)", "kubectl -n x get pods `id`",
    "kubectl -n x get pods > /tmp/o", "kubectl -n x get pods < /tmp/i", "kubectl -n x get pods &", "kubectl -n x get pods\nrm y", "kubectl -n x get pods | grep \"$HOME\"",
    "kubectl -n x get pods | grep a; rm y", "kubectl -n x get pods | (cat)", "kubectl -n x get pods | { cat; }", "kubectl -n x get pods 2>&1 >/dev/null",
    "kubectl -n x get pods | grep 'unterminated", "kubectl -n x get pods | ", "kubectl -n x get pods |", "kubectl -n x get pods # c", "kubectl -n x get pods \\; id",
    # tail stages other than grep/head/tail/wc
    "kubectl -n x get pods | jq .", "kubectl -n x get pods | sort", "kubectl -n x get pods | xargs rm", "kubectl -n x get pods | tee /tmp/x", "kubectl -n x get pods | sh",
    "kubectl -n x get pods | cat", "kubectl -n x get pods | grep a | awk '{print}'",
    # not kubectl as the first word
    "KEY=1 kubectl get pods", "sudo kubectl get pods", "/usr/bin/kubectl get pods", "echo kubectl get pods", "env kubectl get pods", "cat x | kubectl get pods", "",
]


class Translator(unittest.TestCase):
    def test_rewritten(self):
        for cmd, want in POSITIVE.items():
            with self.subTest(cmd=cmd):
                self.assertEqual(tr(cmd), want)

    def test_left_alone(self):
        for cmd in NEGATIVE:
            with self.subTest(cmd=cmd):
                self.assertIsNone(tr(cmd), cmd)

    def test_the_run_form_has_the_absolute_kread_path_and_the_shown_form_has_the_short_one(self):
        t = V.kubectl_to_kread("kubectl -n media get pods | wc -l", K); run, shown = t.run, t.shown
        self.assertEqual(run, K + " get pods -n media | wc -l"); self.assertEqual(shown, "agents/bin/kread get pods -n media | wc -l")

    def test_no_headers_never_drops_line_one_by_position(self):   # R2 (security finding 4)
        t = V.kubectl_to_kread("kubectl -n media get pods --no-headers | grep -c Running", K); run, shown = t.run, t.shown
        self.assertNotIn("tail -n +2", run); self.assertIn("grep -vE '^(NAMESPACE +)?(NAME|LAST SEEN)( |$)|^No resources found|^Warning:'", run)
        self.assertEqual(shown, "agents/bin/kread get pods -n media | grep -vE <header/notice lines> | grep -c Running")

    def test_kread_stage_and_the_rest_are_separate_pieces(self):   # R3 #13: verify runs `first` alone, then feeds `post` its output
        t = V.kubectl_to_kread("kubectl -n media get deploy foo --no-headers | wc -l", K)
        self.assertEqual(t.first, K + " get deploy foo -n media"); self.assertEqual(t.post, V.FILTER_NOHDR + " | wc -l"); self.assertFalse(t.errpipe)
        self.assertEqual(t.run, t.first + " | " + t.post)
        t = V.kubectl_to_kread("kubectl -n media get deploy foo | wc -l", K)
        self.assertEqual((t.first, t.post), (K + " get deploy foo -n media", "wc -l"))
        t = V.kubectl_to_kread("kubectl -n media get deploy foo", K)
        self.assertEqual((t.first, t.post, t.run), (K + " get deploy foo -n media", "", K + " get deploy foo -n media"))
        t = V.kubectl_to_kread("kubectl -n media get deploy foo --no-headers 2>&1 | wc -l", K)
        self.assertTrue(t.errpipe); self.assertEqual(t.post, V.FILTER_NOHDR_ERRPIPE + " | wc -l"); self.assertNotIn("Warning", t.post)   # stderr asked for: only the header goes
        self.assertTrue(V.FILTER_NOHDR.endswith("|^No resources found|^Warning:'"))

    def test_absence_expectations(self):
        for e in ("no output", "`no output`", "empty", "nothing", "none", "(none)", "no matches", "0", "`0`", "~0", "contains:0", "`~0`", "0 matches", "zero"):
            with self.subTest(e=e):
                self.assertTrue(V.absence_expected(e), e)
        for e in ("2", "10", "0.5", "0/1", "~Running", "Running", "`1/1 Running`", "~no route", "1"):
            with self.subTest(e=e):
                self.assertFalse(V.absence_expected(e), e)

    def test_kread_flag_order_is_the_role_guards_shape_order(self):     # -n/-A, -l, --wide, --tail: the guard's `bin_rule` takes them in that order only
        self.assertEqual(tr("kubectl get pods --wide-never -n a") , None)
        self.assertEqual(tr("kubectl -o wide -l a=b -n x get pods"), "agents/bin/kread get pods -n x -l a=b --wide")


class KreadAgrees(unittest.TestCase):
    """Whatever the translator rewrites, the real kread accepts; and the facts the translator copies are kread's own."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="verify-kread-bin-"))
        cls.argv = cls.tmp / "kubectl.argv"
        fake = cls.tmp / "kubectl"      # logs its argv to a file, prints a header and two rows
        fake.write_text(f'#!/bin/sh\necho "$*" >> {cls.argv}\nprintf "NAME READY STATUS\\na 1/1 Running\\nb 1/1 Running\\n"\n'); fake.chmod(0o755)

    def sh(self, cmd):
        self.argv.unlink(missing_ok=True)
        return subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, env={**os.environ, "PATH": f"{self.tmp}:{os.environ['PATH']}"}, cwd=self.tmp)

    def test_every_rewritten_command_is_accepted_by_the_real_kread(self):
        for cmd in POSITIVE:
            with self.subTest(cmd=cmd):
                run = V.kubectl_to_kread(cmd, str(KREAD)).run
                r = self.sh(run)
                self.assertNotIn("kread: refused", r.stdout + r.stderr, run)
                self.assertTrue(self.argv.exists(), run)           # kread got as far as calling kubectl

    def test_kubectl_receives_the_flags_the_row_asked_for(self):
        run = V.kubectl_to_kread("kubectl -n kube-system get pods -l app.kubernetes.io/name=traefik -o wide", str(KREAD)).run
        self.sh(run)
        self.assertIn("get pods -l app.kubernetes.io/name=traefik -n kube-system -o wide", self.argv.read_text())
        run = V.kubectl_to_kread("kubectl -n kube-system get pods --no-headers", str(KREAD)).run
        self.assertEqual(self.sh(run).stdout.splitlines(), ["a 1/1 Running", "b 1/1 Running"])        # --no-headers: the header line is gone
        run = V.kubectl_to_kread("kubectl -n m logs job/x --tail 7 --since 5m -c c --previous", str(KREAD)).run
        self.sh(run)
        self.assertIn("logs job/x --tail=7 -n m --since=5m --previous -c c", self.argv.read_text())

    def run_nohdr(self, kubectl_body, cmd="kubectl -n m get pods --no-headers"):
        (self.tmp / "kubectl").write_text(f"#!/bin/sh\n{kubectl_body}\n"); (self.tmp / "kubectl").chmod(0o755)
        run = V.kubectl_to_kread(cmd, str(KREAD)).run
        return self.sh(run).stdout.splitlines()

    def test_no_headers_drops_a_real_header_and_only_a_header(self):   # R2 (security finding 4)
        for name, header in (("plain", "NAME READY STATUS"), ("all-namespaces", "NAMESPACE   NAME   READY   STATUS"), ("events", "LAST SEEN   TYPE   REASON   OBJECT   MESSAGE"),
                             ("events -A", "NAMESPACE   LAST SEEN   TYPE   REASON")):
            with self.subTest(header=name):
                self.assertEqual(self.run_nohdr(f'printf "{header}\\nrow1 x\\nrow2 y\\n"'), ["row1 x", "row2 y"])

    def test_no_headers_keeps_a_one_line_error_that_is_line_one(self):   # R2: Forbidden / Timeout / ServiceUnavailable come back on line 1 (kread folds stderr in)
        for err in ('Error from server (Forbidden): pods is forbidden: User "x" cannot list resource "pods"',
                    "Error from server (Timeout): request did not complete within requested timeout 20s",
                    "Error from server (ServiceUnavailable): the server is currently unable to handle the request",
                    "The connection to the server localhost:8080 was refused - did you specify the right host or port?"):
            with self.subTest(err=err[:40]):
                out = self.run_nohdr(f"echo '{err}' >&2; exit 1")
                self.assertEqual(out, [err])
                self.assertEqual(self.run_nohdr(f"echo '{err}' >&2; exit 1", "kubectl -n m get pods --no-headers | grep -v Running"), [err])   # the absence check sees it

    def test_kread_refuses_what_the_translator_declines(self):
        for argv in ("describe pods -n x", "describe deploy x -n x", "describe jobs x", "get secrets -n x", "get configmaps", "get ingressroute", "logs x --tail 501",
                     "logs x --tail 0", "logs x -A", "logs pod/x", "logs sts/x", "get pods -n a -A", "describe svc -A", "get pods -o json", "get pods --raw x", "get pods --template x"):
            with self.subTest(argv=argv):
                r = subprocess.run([str(KREAD), *shlex.split(argv)], capture_output=True, text=True, env={**os.environ, "PATH": f"{self.tmp}:{os.environ['PATH']}"})
                self.assertEqual(r.returncode, 2, argv); self.assertIn("kread: refused", r.stderr)

    def test_resource_list_and_describe_rule_are_kreads_own(self):
        text = KREAD.read_text()
        res = re.search(r'case "\$res" in\n(.*?)\) ;;', text, re.S).group(1)
        self.assertEqual(set(re.findall(r"[a-z]+", res)), set(V.KREAD_RES))
        deny = re.search(r'case "\$verb:\$res" in (.*?)\) die', text, re.S).group(1)
        self.assertEqual(set(re.findall(r"describe:([a-z]+)", deny)), set(V.KREAD_NO_DESCRIBE))

    def test_argument_regexes_are_kreads_own(self):
        text = KREAD.read_text()
        self.assertIn("^[a-z0-9][a-z0-9.-]{0,252}$", text); self.assertIn("^[A-Za-z0-9._/=,-]{1,200}$", text)
        self.assertIn("^[1-9][0-9]{0,3}[smh]$", text); self.assertIn("^[1-9][0-9]{0,2}$", text); self.assertIn("-le 500", text)
        self.assertIn("^((deploy|deployment|job|statefulset|daemonset)/)?[a-z0-9][a-z0-9.-]{0,252}$", text)
        self.assertEqual((V.RE_NAME.pattern, V.RE_SEL.pattern, V.RE_SINCE.pattern, V.RE_TAIL.pattern),
                         ("[a-z0-9][a-z0-9.-]{0,252}", "[A-Za-z0-9._/=,-]{1,200}", "[1-9][0-9]{0,3}[smh]", "[1-9][0-9]{0,2}"))


REPORT = """# demo
## Attestations
| Claim | Verify with | Expected |
|---|---|---|
| running pods | `kubectl -n media get pods --no-headers \\| grep -c Running` | 2 |
| lists nodes | `kubectl get nodes -o wide` | ~Running |
| jsonpath row | `kubectl -n games get deploy romm -o jsonpath='{.spec.suspend}'` | false |
| exec row | `kubectl -n games exec deploy/romm -- ls` | ~x |
| mutating row | `kubectl delete pod romm -n games` | ~x |
| guard still sees the rewrite | `kubectl -n media get pods \\| grep -c x /home/agent/.kube/config` | 0 |
| no non-running pods | `kubectl -n media get pods --no-headers \\| grep -v Running` | no output |
| zero non-running pods | `kubectl -n media get pods --no-headers \\| grep -v Running \\| wc -l` | 0 |
| deploy foo is there | `kubectl -n media get deploy foo --no-headers \\| wc -l` | 1 |
| deploy foo is gone (the error text is the data) | `kubectl -n media get deploy foo 2>&1 \\| grep -c NotFound` | 1 |
| error text asked for | `kubectl -n media get deploy foo --no-headers \\| grep NotFound` | ~NotFound |
| count with failure words in passing | `kubectl -n media get deploy foo --no-headers \\| wc -l` | 1 (no errors) |
| direct kread: foo lines | `agents/bin/kread get deploy foo -n media \\| grep -c foo` | 1 |
| direct kread: rows counted | `agents/bin/kread get deploy foo -n media \\| wc -l` | 1 |
| direct kread: zero rows | `agents/bin/kread get deploy foo -n media \\| wc -l` | 0 |
| kubectl: nothing not running | `kubectl -n media get pods --no-headers \\| grep -v Running \\| wc -l` | 0 |
| kubectl: none pending | `kubectl -n media get pods \\| grep -c Pending` | 0 |
| kubectl: error text kept in the pipe | `kubectl -n media get pods 2>&1 \\| grep -c Timeout` | 1 |
"""


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="verify-kread-e2e-"))
        (self.tmp / "agents/bin").mkdir(parents=True)
        self.marker = self.tmp / "kread-ran"
        kr = self.tmp / "agents/bin/kread"       # the fake the roled run will translate to (the guard accepts kread only from <AGENTS_REPO>/agents/bin)
        self.mode = self.tmp / "kread-mode"      # "error": kread prints a one-line API error as its first line and exits 1, like kubectl through kread's 2>&1
        kr.write_text(f"""#!/bin/sh
echo "$*" >> {self.marker}
case "$(cat {self.mode} 2>/dev/null)" in
  error) echo 'Error from server (Forbidden): pods is forbidden'; exit 1;;
  notfound) echo 'Error from server (NotFound): deployments.apps "foo" not found'; exit 1;;
  noresources) echo 'No resources found in media namespace.'; exit 0;;
  warning) echo 'Warning: policy/v1beta1 PodSecurityPolicy is deprecated in v1.21+'; echo 'No resources found in media namespace.'; exit 0;;
  warnonly) echo 'Warning: apps/v1beta1 is deprecated'; exit 0;;
  warnrows) echo 'Warning: apps/v1beta1 is deprecated'; printf 'NAME READY\\nfoo 1/1\\n'; exit 0;;
  one) printf 'NAME READY\\nfoo 1/1\\n'; exit 0;;
esac
printf "NAME READY STATUS\\na 1/1 Running\\nb 1/1 Running\\n"
"""); kr.chmod(0o755)
        self.bin = self.tmp / "bin"; self.bin.mkdir()
        kc = self.bin / "kubectl"                 # what an UNROLED run executes as written
        kc.write_text(f"""#!/bin/sh
echo "kubectl-as-written $*" >> {self.marker}.kubectl
if [ "$(cat {self.mode} 2>/dev/null)" = apierror ]; then echo 'Error from server (Timeout): request did not complete within requested timeout 20s' >&2; exit 1; fi
case "$*" in *--no-headers*) ;; *) echo "kubectl-ran $*"; echo "NAME READY STATUS";; esac
printf "a 1/1 Running\\nb 1/1 Running\\n"
"""); kc.chmod(0o755)
        (self.tmp / "r.md").write_text(REPORT)
        self.hole = self.tmp / "home"; (self.hole / ".claude/sessions").mkdir(parents=True)

    def run_verify(self, role):
        env = {**os.environ, "AGENTS_REPO": str(self.tmp), "AGENT_ROLE": role, "HOME": str(self.hole), "ROLE_GUARD_STATE": str(self.tmp / "state"),
               "PATH": f"{self.bin}:{os.environ['PATH']}"}
        r = subprocess.run([sys.executable, str(VERIFY), str(self.tmp / "r.md")], capture_output=True, text=True, env=env, cwd=self.tmp)
        rec = (self.tmp / "agents/state/evals/reports/r.verify.md").read_text()
        rows = {l.split("|")[1].strip(): [c.strip() for c in l.split("|")[2:4]] for l in rec.splitlines() if l.startswith("| ") and not l.startswith("| Claim")}
        return r, rec, rows

    def test_roled_run_translates_a_get_row_and_passes_it(self):
        r, rec, rows = self.run_verify("coordinator")
        self.assertEqual(r.returncode, 0, r.stderr)
        res, actual = rows["running pods"]
        self.assertEqual(res, "PASS", rec)
        self.assertTrue(actual.startswith("via kread: agents/bin/kread get pods -n media / grep -vE <header/notice lines> / grep -c Running"), actual)   # the record's table writer turns `|` into `/`
        self.assertEqual(rows["lists nodes"][0], "PASS"); self.assertIn("via kread: agents/bin/kread get nodes --wide", rows["lists nodes"][1])
        self.assertIn("get pods -n media", self.marker.read_text())
        self.assertFalse(Path(str(self.marker) + ".kubectl").exists())          # kubectl itself never ran

    def test_absence_expected_via_kread_is_check_never_pass(self):   # R2 (security finding 4)
        r, rec, rows = self.run_verify("coordinator")
        for claim in ("no non-running pods", "zero non-running pods"):
            res, actual = rows[claim]
            self.assertEqual(res, "CHECK", (claim, actual)); self.assertIn("via kread:", actual); self.assertIn("absence expected via kread", actual)
        self.assertEqual(rows["running pods"][0], "PASS")          # a presence check through kread still PASSes

    def test_a_one_line_api_error_does_not_pass_an_absence_check_via_kread(self):   # R2: the old `tail -n +2` ate it and printed nothing
        self.mode.write_text("error")
        r, rec, rows = self.run_verify("coordinator")
        res, actual = rows["no non-running pods"]
        self.assertEqual(res, "FAIL", (res, actual)); self.assertIn("Forbidden", actual)
        self.assertNotEqual(rows["zero non-running pods"][0], "PASS"); self.assertNotEqual(rows["running pods"][0], "PASS")

    # ---- R3 #13: the kread stage runs on its own; its failure is the row's failure; stderr-ish lines are not counted ----------------------------------------
    def row(self, mode, claim):
        self.mode.write_text(mode)
        r, rec, rows = self.run_verify("coordinator")
        return rows[claim]

    def test_count_of_one_passes_only_for_a_real_row(self):
        self.assertEqual(self.row("one", "deploy foo is there")[0], "PASS")
        res, actual = self.row("warnrows", "deploy foo is there")           # a Warning: line beside the real row is not a second line
        self.assertEqual(res, "PASS", actual)

    def test_notfound_with_wc_and_expected_one_fails_not_passes(self):
        res, actual = self.row("notfound", "deploy foo is there")
        self.assertEqual(res, "FAIL", actual); self.assertIn("kread exited 1", actual); self.assertIn("NotFound", actual)

    def test_no_resources_found_with_wc_and_expected_one_does_not_pass(self):
        res, actual = self.row("noresources", "deploy foo is there")
        self.assertNotEqual(res, "PASS", actual); self.assertIn("via kread:", actual); self.assertNotIn("No resources found", actual)   # dropped, so wc counts 0
        self.assertTrue(re.search(r"⏎ 0\b", actual) or actual.rstrip().endswith("0"), actual)

    def test_warning_lines_with_wc_and_expected_one_do_not_pass(self):
        for mode in ("warning", "warnonly"):          # "warnonly": ONE Warning: line and nothing else - counted, it would read as "1 deploy"
            with self.subTest(mode=mode):
                res, actual = self.row(mode, "deploy foo is there")
                self.assertNotEqual(res, "PASS", actual); self.assertNotIn("Warning:", actual)

    def test_api_failures_other_than_notfound_fail_the_count_too(self):
        for mode in ("error",):
            self.assertEqual(self.row(mode, "deploy foo is there")[0], "FAIL")

    def test_a_row_that_asks_for_stderr_in_the_pipe_may_count_the_error(self):   # `2>&1 | grep -c NotFound` is a legitimate "it is gone" check
        res, actual = self.row("notfound", "deploy foo is gone (the error text is the data)")
        self.assertEqual(res, "PASS", actual); self.assertNotIn("kread exited", actual)

    # ---- R4 #24: a failed first stage is excused only by the Expected's OWN text appearing in that stage's output --------------------------------------------
    def test_expected_text_in_the_failed_stage_output_excuses_the_exit_status(self):
        res, actual = self.row("notfound", "error text asked for")           # `| grep NotFound`, Expected ~NotFound: the failure is what the row looks at
        self.assertEqual(res, "PASS", actual); self.assertNotIn("exited", actual)

    def test_failure_words_used_in_passing_do_not_excuse_a_failed_stage(self):
        res, actual = self.row("notfound", "count with failure words in passing")   # Expected "1 (no errors)": 'error' is a failure word, but its text is nowhere in the output
        self.assertEqual(res, "FAIL", actual); self.assertIn("kread exited 1", actual)

    # ---- R4 #23: the first stage runs alone for ANY row that starts with kubectl or kread, roled or not ----------------------------------------------------
    def test_unroled_kubectl_pipe_fails_on_an_api_error_instead_of_passing(self):
        self.mode.write_text("apierror")
        r, rec, rows = self.run_verify("")
        res, actual = rows["kubectl: nothing not running"]                  # `kubectl ... --no-headers | grep -v Running | wc -l`, Expected 0: stderr never reached the pipe
        self.assertEqual(res, "FAIL", actual); self.assertIn("kubectl exited 1", actual); self.assertIn("Timeout", actual)
        self.assertEqual(rows["kubectl: none pending"][0], "FAIL")          # `grep -c Pending` over nothing is a true 0 - but the read failed
        self.assertNotIn("via kread", rec)

    def test_unroled_kubectl_pipe_still_passes_when_the_read_works(self):
        r, rec, rows = self.run_verify("")
        self.assertEqual(rows["kubectl: nothing not running"][0], "PASS", rows["kubectl: nothing not running"])   # a real kubectl is no kread: no absence CHECK
        self.assertEqual(rows["kubectl: none pending"][0], "PASS", rows["kubectl: none pending"])                  # `grep -c` exits 1 on zero: the true 0 (R4 #22)
        self.assertEqual(rows["running pods"][0], "PASS")

    def test_unroled_kubectl_with_stderr_in_the_pipe_is_not_failed_by_the_exit_status(self):
        self.mode.write_text("apierror")
        r, rec, rows = self.run_verify("")
        self.assertEqual(rows["kubectl: error text kept in the pipe"][0], "PASS", rows["kubectl: error text kept in the pipe"])

    def test_direct_kread_rows_keep_kreads_exit_the_notice_drop_and_the_absence_check(self):
        for role in ("", "coordinator"):
            with self.subTest(role=role):
                self.mode.write_text("notfound")
                res, actual = self.run_verify(role)[2]["direct kread: foo lines"]    # the NotFound line mentions "foo": counted, it would read as 1 - kread exited 1
                self.assertEqual(res, "FAIL", actual); self.assertIn("kread exited 1", actual)
                self.mode.write_text("noresources")
                rows = self.run_verify(role)[2]
                res, actual = rows["direct kread: rows counted"]                     # "No resources found" is not a row: 0, not 1
                self.assertEqual(res, "FAIL", actual)                                # Expected 1, got the bare number 0
                res, actual = rows["direct kread: zero rows"]                        # Expected 0 and got it - via kread, so an absence: CHECK, never PASS
                self.assertEqual(res, "CHECK", actual); self.assertIn("absence expected via kread", actual); self.assertNotIn("via kread:", actual)   # (written as kread: not a rewrite)
                self.mode.write_text("one")
                self.assertEqual(self.run_verify(role)[2]["direct kread: foo lines"][0], "PASS")

    def test_roled_run_leaves_jsonpath_and_exec_rows_refused_and_mutations_refused(self):
        r, rec, rows = self.run_verify("coordinator")
        for claim in ("jsonpath row", "exec row"):
            self.assertEqual(rows[claim][0], "REFUSED"); self.assertIn("roled caller, outside the read allowlist", rows[claim][1]); self.assertNotIn("via kread", rows[claim][1])
        self.assertEqual(rows["mutating row"][0], "REFUSED"); self.assertIn("would write/mutate", rows["mutating row"][1])

    def test_the_role_guard_still_judges_the_rewritten_command(self):
        r, rec, rows = self.run_verify("coordinator")
        res, actual = rows["guard still sees the rewrite"]
        self.assertEqual(res, "REFUSED"); self.assertIn("credential", actual); self.assertIn("[tried via kread: agents/bin/kread get pods -n media", actual)

    def test_roled_run_without_an_executable_kread_translates_nothing(self):   # merge's green-check scratch AGENTS_REPO has none
        (self.tmp / "agents/bin/kread").chmod(0o644)
        r, rec, rows = self.run_verify("coordinator")
        self.assertEqual(rows["running pods"][0], "REFUSED"); self.assertNotIn("via kread", rec)

    def test_unroled_run_is_untouched(self):
        r, rec, rows = self.run_verify("")
        self.assertNotIn("via kread", rec)                                                       # nothing was rewritten ...
        self.assertTrue(all(l.startswith("get deploy foo -n media") for l in self.marker.read_text().splitlines()))   # ... the fake kread ran only for the rows WRITTEN as kread
        self.assertIn("kubectl-as-written -n media get pods --no-headers", Path(str(self.marker) + ".kubectl").read_text())
        self.assertNotEqual(rows["running pods"][0], "REFUSED")                                # run as written (the fake kubectl prints one line: CHECK/FAIL, not REFUSED)
        self.assertIn("kubectl-ran", rows["lists nodes"][1]); self.assertIn("kubectl-ran", rows["jsonpath row"][1])
        self.assertNotIn("absence expected via kread", rec)                                     # (nothing unroled was ever via kread)

    def test_record_header_carries_the_caller(self):
        for role, want in (("coordinator", "coordinator"), ("", "interactive")):
            with self.subTest(role=role):
                r, rec, _ = self.run_verify(role)
                m = re.search(r"^caller: (\S+) \u00b7 (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d)$", rec, re.M)
                self.assertIsNotNone(m, rec); self.assertEqual(m.group(1), want)
                self.assertRegex(rec.splitlines()[0], r"^# Verifier record \u2014 r \u2014 \d{4}-")           # the title line is still first


def load_guard():
    loader = SourceFileLoader("role_guard_under_test", str(ROOT / "agents/hooks/role-guard.py"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)); loader.exec_module(mod)
    return mod


class GuardTokens(unittest.TestCase):
    """R3 #14: the role guard treats `by hand`, `by the adjutant`, `caller: adjutant|interactive` and a `waiver:` line in an evals/reports record as ATTENDED
    attribution the coordinator may neither write nor edit. Nothing verify itself writes into a record may contain one of those tokens, or every roled
    record with such a row becomes unwritable ("re-run verify" -> same record -> same deny)."""
    @classmethod
    def setUpClass(cls):
        cls.rg = load_guard()

    def test_the_guards_tokens_are_what_this_test_thinks_they_are(self):   # the test is only worth something while it tracks the real regex
        self.assertTrue(self.rg.attended("done by hand"));         self.assertTrue(self.rg.attended("resolved by the adjutant"))
        self.assertTrue(self.rg.attended("caller: adjutant"));     self.assertTrue(self.rg.attended("- waiver: x \u2014 y \u2014 adjutant 2026-10-28T10:00:00"))
        self.assertFalse(self.rg.attended("caller: coordinator")); self.assertFalse(self.rg.attended("Run by `agents/bin/verify` (cwd /x)"))

    def test_no_string_constant_in_verify_matches_the_guards_attended_regex(self):
        import ast
        tree = ast.parse(VERIFY.read_text())
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
        # docstrings (the --help text, function notes) are never written into a record; every other string constant could be
        bad = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and self.rg.attended(n.value)]
        self.assertEqual(bad, [])

    def test_the_named_record_strings_do_not_match(self):
        for name in ("ABSENCE_WHY", "FILTER_SHOWN", "FILTER_NOHDR", "FILTER_NOHDR_ERRPIPE"):
            with self.subTest(name=name):
                self.assertFalse(self.rg.attended(getattr(V, name)), name)
        self.assertIn("unroled kubectl run", V.ABSENCE_WHY)

    def test_a_roled_record_with_every_kind_of_row_is_not_attended(self):
        # every Actual a roled run can write: via-kread PASS, absence CHECK, kread-exit FAIL, tried-via REFUSED, write REFUSED, plain REFUSED
        e2e = EndToEnd("test_absence_expected_via_kread_is_check_never_pass"); e2e.setUp()
        try:
            for mode, want in (("", "CHECK"), ("notfound", "FAIL")):
                e2e.mode.write_text(mode)
                r, rec, rows = e2e.run_verify("coordinator")
                self.assertTrue(any(v[0] == want and "via kread" in v[1] for v in rows.values()), (mode, rows))
                self.assertFalse(self.rg.attended(rec), [l for l in rec.splitlines() if self.rg.attended(l)])
                self.assertIn("caller: coordinator", rec)
        finally:
            shutil.rmtree(e2e.tmp, ignore_errors=True)


    # ---- R4 #29a: command output (a `git log` subject saying "adjutant by hand") and report text must not make a ROLED record attended ----------------------
    TOKEN_REPORT = ("## Attestations\n| Claim | Verify with | Expected |\n|---|---|---|\n"
                    "| checked by hand last week | `echo 'fix: reviewed by the adjutant, then BY   HAND, caller: adjutant, caller:interactive, waiver: x'` | ~reviewed |\n")

    def test_tokens_in_output_and_claims_are_neutralised_for_a_roled_record(self):
        e2e = EndToEnd("test_absence_expected_via_kread_is_check_never_pass"); e2e.setUp()
        try:
            (e2e.tmp / "r.md").write_text(self.TOKEN_REPORT)
            r, rec, rows = e2e.run_verify("coordinator")
            self.assertFalse(self.rg.attended(rec), [l for l in rec.splitlines() if self.rg.attended(l)])      # the guard's own regex
            self.assertEqual(list(rows.values())[0][0], "PASS")                                                # the row still grades on the real output
            self.assertIn("by\u00b7hand", rec); self.assertIn("by\u00b7the\u00b7adjutant", rec); self.assertIn("caller:\u00b7adjutant", rec); self.assertIn("caller:\u00b7interactive", rec)
            self.assertIn("waiver\u00b7:", rec); self.assertIn("checked by\u00b7hand last week", rec)
            self.assertIn("caller: coordinator", rec)                                                         # the header itself is unchanged
        finally:
            shutil.rmtree(e2e.tmp, ignore_errors=True)

    def test_an_unroled_record_keeps_the_text_as_written(self):   # the adjutant's own by-hand records are how attended evidence is made
        e2e = EndToEnd("test_absence_expected_via_kread_is_check_never_pass"); e2e.setUp()
        try:
            (e2e.tmp / "r.md").write_text(self.TOKEN_REPORT)
            r, rec, rows = e2e.run_verify("")
            self.assertTrue(self.rg.attended(rec)); self.assertNotIn("\u00b7", rec.split("| Claim")[1]); self.assertIn("checked by hand last week", rec)
        finally:
            shutil.rmtree(e2e.tmp, ignore_errors=True)

    def test_neutralise_leaves_everything_else_alone(self):
        self.assertEqual(V.neutralise("nothing to see: standby, handy, adjutants, caller: coordinator, waivers"), "nothing to see: standby, handy, adjutants, caller: coordinator, waivers")
        self.assertFalse(self.rg.attended(V.neutralise("by hand / by the adjutant / caller: adjutant / caller:interactive / waiver: x / By\tHand / BY THE ADJUTANT")))


if __name__ == "__main__":
    unittest.main()
