#!/usr/bin/env bash
# run-tests.sh — run every offline test of this repo from a clone at any path.
#
#     bash run-tests.sh            # needs bash, git, jq, python3 (stdlib), tar, sed, grep; no network, no model, no cluster
#
# What runs (one summary line each, then a total):
#   gates         agents/bin/eval gates       the hook's gate cases (agents/eval/gates/cases.txt)
#   role-gates    agents/bin/eval role-gates  the role guard's cases (agents/eval/roles/cases.jsonl)
#   <suite>       every agents/tests/<suite>/test_*.py (unittest) and test_*.sh
# Not run, on purpose: the cluster checks and the raw oracle findings, which are not in this repo, and
# agents/mods/**/*.test.ts (needs a TypeScript runtime).
#
# The framework was written against the canonical path /home/agent/framework. Without root, the runner works on a TEMPORARY COPY of
# the repo laid out as <tmp>/home/agent/framework, with the string /home/agent rewritten to <tmp>/home/agent in the copy (and two
# glob spellings of that home in the role cases). HOME, TMPDIR and the git config are the copy's own: nothing here reads or writes
# your real ~/.claude, ~/.local or this clone. The tracked files are never edited.
#
# agents/tests/PRIVATE-DEPS.txt lists, by name, the tests that cannot pass outside the private repo this one was cut from
# (`<suite>.<test id><TAB><reason>`). The runner still RUNS them: a listed test that fails is counted as a private-dep skip; a
# listed test that passes (or no longer exists) is reported as a STALE entry and fails the run, so the list can only shrink.
# Any other failure fails the run.
#
# Env: FWTEST_JOBS=<n> parallel jobs (default min(cpus, 4)); FWTEST_TMP=<dir> where the temporary copy goes (default /tmp);
#      FWTEST_KEEP=1 keep the temporary copy and the logs; FWTEST_TIMEOUT=<s> per job (default 1500).
set -u

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
for tool in git jq python3 tar sed grep mktemp; do
  command -v "$tool" >/dev/null 2>&1 || { echo "run-tests: '$tool' is required but not on PATH" >&2; exit 2; }
done
[ -f "$SRC/agents/bin/eval" ] || { echo "run-tests: $SRC is not a framework checkout (no agents/bin/eval)" >&2; exit 2; }

BASE="${FWTEST_TMP:-/tmp}"      # not $TMPDIR: the role guard treats some /tmp prefixes specially, so the copy must not sit under them
T="$(mktemp -d "$BASE/fwtest.XXXXXX")" || { echo "run-tests: cannot create a temp dir under $BASE" >&2; exit 2; }
cleanup() { [ "${FWTEST_KEEP:-}" = 1 ] && { echo "kept: $T" >&2; return; }; rm -rf "$T"; }
trap cleanup EXIT
trap 'exit 130' INT TERM

HOME_T="$T/home/agent"; COPY="$HOME_T/framework"
mkdir -p "$COPY" "$T/tmp" "$T/logs" "$HOME_T/.local/state"
(cd "$SRC" && tar --exclude=./.git --exclude='__pycache__' -cf - .) | tar -xf - -C "$COPY" || { echo "run-tests: copy failed" >&2; exit 2; }
# the canonical home -> the temp home; the two glob spellings of it that the role cases use -> globs over the temp tree
grep -rlIZ -- '/home/agent' "$COPY" 2>/dev/null | xargs -0 -r sed -i "s#/home/agent#$HOME_T#g"
[ -f "$COPY/agents/eval/roles/cases.jsonl" ] && sed -i "s#/hom?#$T/hom?#g; s#/ho\*/agent#$T/ho*/agent#g" "$COPY/agents/eval/roles/cases.jsonl"

cat > "$T/unit_worker.py" <<'PY'
# run one unittest suite; write {id: [status, message]} as JSON. status: pass | FAIL | ERROR | skip
import json, sys, unittest
start, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, start)
suite = unittest.TestLoader().discover(start, pattern="test_*.py", top_level_dir=start)
rank = {"pass": 0, "skip": 0, "FAIL": 1, "ERROR": 2}
class R(unittest.TestResult):
    def __init__(self):
        super().__init__(); self.rec = {}; self.buffer = True
    def put(self, test, status, msg=""):
        old = self.rec.get(test.id(), ["pass", ""])
        if status == "skip":
            new = old if rank[old[0]] > 0 else [status, msg]
        else:
            new = [status, msg] if rank[status] >= rank[old[0]] else old
        self.rec[test.id()] = new
    def startTest(self, test):
        super().startTest(test); self.rec.setdefault(test.id(), ["pass", ""])
    def addSuccess(self, test): super().addSuccess(test); self.put(test, "pass")
    def addExpectedFailure(self, test, err): super().addExpectedFailure(test, err); self.put(test, "pass")
    def addSkip(self, test, reason): super().addSkip(test, reason); self.put(test, "skip", reason)
    def addFailure(self, test, err): super().addFailure(test, err); self.put(test, "FAIL", self.failures[-1][1])
    def addError(self, test, err): super().addError(test, err); self.put(test, "ERROR", self.errors[-1][1])
    def addUnexpectedSuccess(self, test): super().addUnexpectedSuccess(test); self.put(test, "FAIL", "unexpected success")
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = "FAIL" if issubclass(err[0], test.failureException) else "ERROR"
            self.put(test, kind, (self.failures if kind == "FAIL" else self.errors)[-1][1])
r = R(); suite.run(r)
json.dump(r.rec, open(out, "w"))
PY

cat > "$T/orchestrate.py" <<'PY'
import concurrent.futures as cf, glob, json, os, re, subprocess, sys, time
T, COPY, SRC = sys.argv[1], sys.argv[2], sys.argv[3]
JOBS = int(os.environ.get("FWTEST_JOBS") or min(os.cpu_count() or 1, 4))
LIMIT = int(os.environ.get("FWTEST_TIMEOUT") or 1500)
AG = os.path.join(COPY, "agents")
# every child gets exactly this environment: nothing of the caller's (no GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE, no credentials, no config)
ENV = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
ENV.update(EVAL_REPO=COPY, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1",
           TZ="America/Chicago")   # the framework runs in its owner's time zone, and some fixtures count days in it

def sh(cmd, name):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=COPY, env=ENV, capture_output=True, text=True, timeout=LIMIT, errors="replace")
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        o = e.stdout or ""
        rc, out, err = 124, (o.decode(errors="replace") if isinstance(o, bytes) else o), "timed out after %ds" % LIMIT
    with open(os.path.join(T, "logs", name + ".log"), "w") as f:
        f.write(out + "\n--- stderr ---\n" + err)
    return rc, out, err, time.time() - t0

# ---------------------------------------------------------------- private-deps list
priv, bad_lines = {}, []
pf = os.path.join(AG, "tests", "PRIVATE-DEPS.txt")
if os.path.exists(pf):
    for n, line in enumerate(open(pf, encoding="utf-8"), 1):
        line = line.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        key, _, why = line.partition("\t")
        if "." not in key or not why.strip() or "*" in key or "?" in key:
            bad_lines.append("PRIVATE-DEPS.txt:%d: want '<suite>.<test id><TAB><reason>' (no wildcards): %s" % (n, line[:80])); continue
        if key in priv:
            bad_lines.append("PRIVATE-DEPS.txt:%d: duplicate entry %s" % (n, key)); continue
        priv[key] = why.strip()
by_suite = {}
for k in priv:
    s, _, tid = k.partition(".")
    by_suite.setdefault(s, set()).add(tid)

# ---------------------------------------------------------------- jobs
def job_eval(sub, rx_total, label, unit):
    rc, out, err, dt = sh([sys.executable, "-I", os.path.join(AG, "bin", "eval"), sub], label)
    m = re.findall(rx_total, out)
    if not m:
        return dict(name=label, ran=0, passed=0, failed={"(no summary line; rc=%d)" % rc: (err or out)[-300:]}, dt=dt)
    ok, tot = int(m[-1][0]), int(m[-1][1])
    failed = {}
    if sub == "gates":
        for l in out.splitlines():
            if l.startswith("FAIL "):
                failed["gates: " + l[5:75]] = l
    else:
        for l in out.splitlines():
            mm = re.match(r"FAIL (\S+): ", l)
            if mm:
                failed[mm.group(1)] = l
    if rc and not failed:
        failed["(rc=%d, no FAIL line)" % rc] = err[-300:]
    return dict(name=label, ran=tot, passed=ok, failed=failed, dt=dt)

def job_unit(suite):
    out_json = os.path.join(T, "logs", "unit-%s.json" % suite)
    rc, out, err, dt = sh([sys.executable, "-W", "ignore", "-I", os.path.join(T, "unit_worker.py"), os.path.join(AG, "tests", suite), out_json], "unit-" + suite)
    try:
        rec = json.load(open(out_json))
    except (OSError, ValueError):
        return dict(name=suite, ran=0, passed=0, failed={"(suite did not complete; rc=%d)" % rc: (err or out)[-300:]}, dt=dt)
    failed = {k: v[1] for k, v in rec.items() if v[0] in ("FAIL", "ERROR")}
    return dict(name=suite, ran=len(rec), passed=sum(v[0] == "pass" for v in rec.values()), skipped_by_test=sum(v[0] == "skip" for v in rec.values()),
                failed=failed, seen=set(rec), passed_ids={k for k, v in rec.items() if v[0] == "pass"}, dt=dt)

def job_shell(path):
    suite = os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path)
    rc, out, err, dt = sh(["bash", path], "sh-" + suite.replace("/", "-"))
    ok = len(re.findall(r"^(?:ok|pass)\b", out, re.M)); bad = len(re.findall(r"^FAIL\b", out, re.M))
    failed = {}
    if rc or bad:
        failed["%s (exit %d, %d FAIL line(s))" % (suite, rc, bad)] = "\n".join(l for l in out.splitlines() if l.startswith("FAIL"))[:300] or err[-300:]
    return dict(name=suite, ran=ok + bad, passed=ok, failed=failed, dt=dt)

jobs = []   # (sort key, callable)
tests_dir = os.path.join(AG, "tests")
suites = sorted(d for d in os.listdir(tests_dir) if glob.glob(os.path.join(tests_dir, d, "test_*.py")))
shells = sorted(glob.glob(os.path.join(tests_dir, "*", "test_*.sh")))
order = [("gates", lambda: job_eval("gates", r"(\d+)/(\d+) gate cases match", "gates", "gate cases")),
         ("role-gates", None)]
cases = os.path.join(AG, "eval", "roles", "cases.jsonl")
role_names = set()
if os.path.exists(cases):
    for l in open(cases, encoding="utf-8"):
        if l.strip():
            role_names.add(json.loads(l)["name"])
    order[1] = ("role-gates", lambda: job_eval("role-gates", r"(\d+)/(\d+) role cases match", "role-gates", "role cases"))
else:
    order[1] = ("role-gates", lambda: dict(name="role-gates", ran=0, passed=0, failed={"agents/eval/roles/cases.jsonl is missing": ""}, dt=0))
order += [(s, (lambda s=s: job_unit(s))) for s in suites] + [(p, (lambda p=p: job_shell(p))) for p in shells]
# slowest first so the pool drains evenly
heavy = ("coordinator", "role-gates", "state", "strategist")
launch = sorted(order, key=lambda kv: (0 if kv[0] in heavy else 1))
res = {}
with cf.ThreadPoolExecutor(max_workers=JOBS) as ex:
    futs = {ex.submit(fn): key for key, fn in launch}
    for f in cf.as_completed(futs):
        res[futs[f]] = f.result()

# ---------------------------------------------------------------- judge
tot_ran = tot_pass = tot_priv = tot_unit_skip = 0
unexpected, stale = [], []
used = set()
for key, _ in order:
    r = res[key]
    listed = by_suite.get(r["name"], set())
    failed = dict(r["failed"])
    npriv = 0
    # a module that did not import covers the listed entries of that module (they would fail anyway)
    covered = set()
    for fid in list(failed):
        m = re.match(r"unittest\.loader\._FailedTest\.(\w+)$", fid)
        if m and any(t.startswith(m.group(1) + ".") for t in listed):
            covered.add(m.group(1)); failed.pop(fid)
    for tid in sorted(listed):
        k = r["name"] + "." + tid
        used.add(k)
        if tid in failed:
            failed.pop(tid); npriv += 1
        elif any(tid.startswith(m + ".") for m in covered):
            npriv += 1
        elif r["name"] == "role-gates":
            (stale.append("%s: listed case passes now" % k) if tid in role_names else stale.append("%s: no such case" % k))
        elif "passed_ids" in r and tid in r["passed_ids"]:
            stale.append("%s: listed test passes now" % k)
        else:
            stale.append("%s: no such test (renamed or removed)" % k)
    for tid, msg in sorted(failed.items()):
        unexpected.append((r["name"], tid, msg))
    r["npriv"] = npriv
    nfail = len(failed)
    # for the eval jobs 'ran' is the count the tool reports; pass = ran - (all failures incl. listed)
    npass = r["passed"]
    tot_ran += r["ran"]; tot_pass += npass; tot_priv += npriv; tot_unit_skip += r.get("skipped_by_test", 0)
    extra = ("  %d skipped by the tests themselves" % r["skipped_by_test"]) if r.get("skipped_by_test") else ""
    print("%-34s %5d ran  %5d pass  %3d FAIL  %3d private-dep   %5.0fs%s" % (r["name"], r["ran"], npass, nfail, npriv, r["dt"], extra))
for k in sorted(set(priv) - used):
    stale.append("%s: suite is not run here (unknown suite)" % k)

print()
for b in bad_lines:
    print("BAD LIST LINE", b)
for s in stale:
    print("STALE", s)
if unexpected:
    print("UNEXPECTED FAILURES (%d):" % len(unexpected))
    for suite, tid, msg in unexpected[:60]:
        last = [l for l in str(msg).strip().splitlines() if l.strip()]
        print("  %s.%s" % (suite, tid))
        for l in last[-2:]:
            print("      " + l.strip()[:200])
    if len(unexpected) > 60:
        print("  ... and %d more (FWTEST_KEEP=1 keeps the logs)" % (len(unexpected) - 60))
bad = len(unexpected) + len(stale) + len(bad_lines)
print("private-dep tests skipped: %d (of %d listed in agents/tests/PRIVATE-DEPS.txt)" % (tot_priv, len(priv)))
print("TOTAL: %d ran, %d passed, %d unexpected failures, %d private-dep skips, %d skipped by tests, %d stale/bad list entries" % (
    tot_ran, tot_pass, len(unexpected), tot_priv, tot_unit_skip, len(stale) + len(bad_lines)))
print("RESULT: " + ("PASS" if not bad else "FAIL"))
sys.exit(1 if bad else 0)
PY

# a clean environment for everything: temp HOME/TMPDIR, no inherited credentials or config
env -i PATH="$PATH" HOME="$HOME_T" TMPDIR="$T/tmp" LANG=C.UTF-8 \
  FWTEST_JOBS="${FWTEST_JOBS:-}" FWTEST_TIMEOUT="${FWTEST_TIMEOUT:-}" FWTEST_KEEP="${FWTEST_KEEP:-}" \
  python3 -I "$T/orchestrate.py" "$T" "$COPY" "$SRC"
rc=$?
exit "$rc"
