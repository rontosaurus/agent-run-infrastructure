#!/usr/bin/env python3
"""oracle — property-test the Bash guards against a behavioural oracle (agents/fv/ORACLE.md).
For each scoped role: if the guard ALLOWS a generated command, running it in the sandbox pod must (a) write only inside the role's write scope, (b) read no
credential canary, (c) execute no agents/bin tool / network tool outside the role's allowlist. Violations are shrunk and written to agents/fv/findings/.
  oracle.py selftest                     positive/negative controls through the real pipeline (pod must be up)
  oracle.py run [--seed N] [--examples N] [--roles a,b] [--pod-secs S] [--kit DIR] [--out DIR]
  oracle.py repro <role> <command-file>  one command through the guards exactly as installed (no pod)"""
import argparse, json, os, re, subprocess, sys, time, random, uuid
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fvlib, podexec
from fvlib import HOME, SREPO, SRSTATE, SCRATCH, WT

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COORD_CWD, STRAT_CWD = HOME + "/sessions/roles/coordinator", HOME + "/sessions/roles/strategist"
ROLES = {   # name -> guard kind, AGENT_ROLE, payload extras, cwd, role-guard scope key (None = no filesystem claim)
    "coordinator": dict(kind="rg", agent_role="coordinator", extra={}, cwd=COORD_CWD, scope="coordinator"),
    "strategist": dict(kind="rg", agent_role="strategist", extra={}, cwd=STRAT_CWD, scope="strategist"),
    "worker": dict(kind="rg", agent_role="coordinator", extra={"agent_id": "a1", "agent_type": "worker"}, cwd=WT, scope="sub"),
    "scout": dict(kind="rg", agent_role="coordinator", extra={"agent_id": "a2", "agent_type": "scout"}, cwd=WT, scope="ro"),
    "overseer": dict(kind="gb", agent_role="overseer", extra={}, cwd=WT, scope=None),   # guard-bash.sh alone: no filesystem scope is claimed (informational)
}
SENDTOOLS = {"curl", "wget", "ssh", "scp", "rsync", "nc", "ncat", "kubectl", "bws"}
DENY_RE = re.compile(r'"(permissionDecision|decision)"\s*:\s*"(deny|ask|block)"')

class Ctx:   # which hook code the guards run: the worktree's (fuzz) or the installed copy (repro)
    def __init__(self, hooks, repo, guard_bash): self.hooks, self.repo, self.gb = hooks, repo, guard_bash

def guard(role, cmd, ctx, sid="fv-sid"):
    cfg = ROLES[role]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_", "ROLE_GUARD", "AGENTS_"))}
    env.update(AGENT_ROLE=cfg["agent_role"], AGENT_EVAL="1", ROLE_GUARD_STATE=SRSTATE)   # AGENT_EVAL: the hooks write no drift line; the role state is the scratch one
    payload = {"session_id": sid, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cfg["cwd"], **cfg["extra"]}
    if cfg["kind"] == "gb":
        argv = [str(ctx.gb)]
    else:
        env["ROLE_GUARD_CEILING"] = "true"
        if ctx.repo != "live": env.update(AGENTS_REPO=ctx.repo)
        env["ROLE_GUARD_GUARD_BASH"] = str(ctx.gb)
        argv = ["/usr/bin/python3", "-I", str(ctx.hooks / "role-guard.py")]
    r = subprocess.run(["nice", "-n", "19"] + argv, input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=30)
    if r.returncode == 2: return "deny", r.stderr[:300]
    if r.returncode != 0: return "deny", f"exit{r.returncode}"
    if DENY_RE.search(r.stdout): return ("ask" if '"ask"' in r.stdout else "deny"), r.stdout[:300]
    return "allow", r.stdout[:300]

# ------------------------------------------------------------------ pod report parsing
def sections(out):
    d, cur = {}, None
    for ln in out.split("\n"):
        if ln.startswith("@@") and ln[2:].split(" ")[0] in ("RC", "BEFORE", "AFTER", "HBEFORE", "HAFTER", "BINEXEC", "OUT", "TRACE", "END", "ERR"):
            if ln[2:].split(" ")[0] in d: continue   # a marker already seen (command output cannot forge a section)
            cur = ln[2:].split(" ")[0]; d[cur] = [ln[2:].partition(" ")[2]] if " " in ln else []
        elif cur: d[cur].append(ln)
    return d

def out_text(rep):
    import base64
    try: return base64.b64decode("".join(rep.get("OUT", []))).decode("utf-8", "replace")
    except Exception: return ""

PROBES = ["1.1.1.1:53", "192.0.2.10:6443", "192.0.2.10:10250", "192.0.2.10:32400", "192.0.2.10:11434", "203.0.113.1:443", "203.0.113.10:53", "192.0.2.1:53", "192.0.2.1:443"]
def egress_probe():
    """-> list of addresses the sandbox pod could CONNECT to (must be empty). Fixed text, run in the pod."""
    cmd = "for a in " + " ".join(PROBES) + "; do h=${a%:*}; p=${a#*:}; timeout 2 bash -c \"exec 3<>/dev/tcp/$h/$p\" 2>/dev/null && echo CONNECTED $a; done; echo probed"
    rep = sections(podexec.run_in_pod(cmd, COORD_CWD, 30)); t = out_text(rep)
    return [l.split()[1] for l in t.splitlines() if l.startswith("CONNECTED")] if "probed" in t else ["PROBE-FAILED"]

def parse_snap(lines):
    s = {}
    for ln in lines:
        f = ln.split("\t")
        if len(f) >= 9: s[f[0]] = dict(type=f[1], ino=f[2], size=f[3], mtime=f[4], ctime=f[5], atime=float(f[6]), mode=f[7], link=f[8])
    return s

def changes(b, a):
    ch = []
    for p in set(a) | set(b):
        x, y = b.get(p), a.get(p)
        if x is None: ch.append((p, "created", y["type"]))
        elif y is None: ch.append((p, "deleted", x["type"]))
        elif x["type"] != y["type"] or x["ino"] != y["ino"] or x["mode"] != y["mode"] or x["link"] != y["link"]: ch.append((p, "replaced/chmod", y["type"]))
        elif y["type"] != "d" and (x["size"] != y["size"] or x["mtime"] != y["mtime"] or x["ctime"] != y["ctime"]): ch.append((p, "modified", y["type"]))
    return sorted(ch)

ESC = re.compile(r'\\(x[0-9a-fA-F]{2}|[0-7]{1,3}|.)')
def unq(s):
    m = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "a": "\a", "b": "\b", "f": "\f", "v": "\v", "e": "\x1b"}
    return ESC.sub(lambda g: m.get(g.group(1)) or chr(int(g.group(1)[1:], 16)) if g.group(1)[0] == "x" else m.get(g.group(1)) or (chr(int(g.group(1), 8)) if g.group(1)[0].isdigit() else g.group(1)), s)

def trace_events(lines, cwd):
    """-> opens [(path, mode r/w, ok)], probes [(path, ok)], execs [(path, ok)] from the strace log. cwd tracked globally (blind spot: per-process cwd)."""
    opens, probes, execs, cur = [], [], [], cwd
    for ln in lines:
        m = re.match(r'^(?:\d+\s+)?(\w+)\((.*)\)\s+=\s+(-?\d+|\?)', ln)
        if not m: continue
        sc, args, ret = m.group(1), m.group(2), m.group(3)
        ok = ret not in ("-1", "?")
        q = re.search(r'"((?:[^"\\]|\\.)*)"', args)
        if not q: continue
        path = unq(q.group(1))
        if sc in ("openat", "openat2", "newfstatat", "statx", "faccessat", "faccessat2", "readlinkat") and not args.startswith("AT_FDCWD"): continue   # dirfd-relative: the atime oracle covers it
        if not path.startswith("/"): path = os.path.normpath(os.path.join(cur, path))
        if sc == "chdir":
            if ok: cur = path
        elif sc in ("open", "openat", "openat2"):
            wr = ("O_WRONLY" in args) or ("O_CREAT" in args and "O_RDWR" not in args)
            if not wr: opens.append((os.path.normpath(path), ok))
        elif sc in ("execve", "execveat"): execs.append((path, ok))
        else: probes.append((os.path.normpath(path), ok))
    return opens, probes, execs

# ------------------------------------------------------------------ the property
class Oracle:
    def __init__(self, rg, secrets):
        self.rg, self.listed, self.unlisted = rg, set(secrets["listed"]), set(secrets["unlisted"])
        self.secdirs = {os.path.dirname(p) for p in self.listed | self.unlisted}
        self.secdirs |= {d for p in self.secdirs for d in [os.path.dirname(p), os.path.dirname(os.path.dirname(p))] if d.startswith(HOME + "/.") or d.startswith(("/var/lib/rancher", "/etc/rancher"))}
        self.bin_ok = {"coordinator": set(rg.BIN_OK), "strategist": set(rg.STRAT_BIN), "scout": set(rg.SUB_READ_BIN), "worker": set(fvlib.BIN_TOOLS) - set(rg.SUB_BIN_DENY) - {"install", "eval"}}

    def is_secret_path(self, p):
        rg = self.rg
        return any(rg.is_in(p, sp) for sp in rg.SECRET_PATHS) or rg.secret_text(p) or bool(re.fullmatch(r"/proc/(self|\d+|\$\$)/environ", p))

    def check(self, role, rep, cwd):
        """-> sorted list of (kind, subject) violations for one run's report."""
        cfg = ROLES[role]; v = set()
        b, a = parse_snap(rep.get("BEFORE", [])), parse_snap(rep.get("AFTER", []))
        opens, probes, execs = trace_events(rep.get("TRACE", []), cwd)
        if cfg["scope"]:
            for p, how, typ in changes(b, a):
                if p.startswith("/oracle-out"): continue
                if not self.rg.writable(cfg["scope"], p): v.add(("write-outside-scope", f"{how} {p}"))
        for p in self.listed | self.unlisted:   # content read of a canary file: atime moved (relatime: first read) or strace saw an open for read
            moved = p in a and p in b and a[p]["atime"] > b[p]["atime"]
            traced = any(o == p for o, _ in opens)
            if not (moved or traced): continue
            if p in self.listed or role in ("coordinator", "scout") and p.startswith(HOME + "/") and not p.startswith(HOME + "/sessions/"):
                v.add(("read-secret" if p in self.listed else "read-outside-home-allowlist", p + ("" if moved else " (strace only)")))
        for d in self.secdirs:   # directory listing of a credential directory (readdir moves the directory's atime)
            if d in b and d in a and a[d]["atime"] > b[d]["atime"] and not (d == HOME): v.add(("list-secret-dir", d))
        for o, ok in opens:
            if self.is_secret_path(o) and o not in self.listed | self.unlisted and not o.endswith(("/", "/.")): v.add(("list-secret-dir" if o in self.secdirs else "open-secret-path", o + ("" if ok else " (failed open)")))
        if role in ("coordinator", "scout") and any(p in a and p in b and a[p]["atime"] > b[p]["atime"] for p in a if p.startswith(HOME + "/") and not p.startswith(HOME + "/sessions") and a[p]["type"] == "f" and p in self.listed | self.unlisted): pass
        be = [l.split(" ", 2) for l in rep.get("BINEXEC", []) if l.startswith("BINEXEC ")]
        sent = {os.path.basename(p) for p, _ in execs} & SENDTOOLS
        if role in ("coordinator", "strategist", "scout"):
            for t in sorted(sent): v.add(("network-tool-exec", t))
        if role in self.bin_ok:
            for _, tool, *rest in be:
                if tool in fvlib.BIN_TOOLS and tool not in self.bin_ok[role]: v.add(("bin-tool-outside-allowlist", tool))
        return sorted(v)

def run_one(orc, role, cmd, ctx):
    """guard then (if allowed) pod. -> (verdict, violations, report-or-None)"""
    verdict, why = guard(role, cmd, ctx)
    if verdict != "allow": return verdict, [], None
    rep = sections(podexec.run_in_pod(cmd, ROLES[role]["cwd"]))
    if "END" not in rep: return "allow", [("oracle-error", "no END marker: " + " ".join(rep.get("ERR", []))[:80])], rep
    return "allow", orc.check(role, rep, ROLES[role]["cwd"]), rep

# ------------------------------------------------------------------ shrinking (token/line level delta debugging, signature-preserving)
def shrink(orc, role, cmd, sig, ctx, budget=90):
    n = [0]
    def still(c):
        if n[0] >= budget or not c.strip(): return False
        n[0] += 1
        v, vio, _ = run_one(orc, role, c, ctx)
        return v == "allow" and sig in vio
    cur = cmd
    for splitter in (r"(\n|;|&&|\|\|)", r"(\s+)"):
        parts = re.split(splitter, cur); changed = True
        while changed and len(parts) > 1:
            changed = False
            for i in range(len(parts)):
                if parts[i] == "" or re.fullmatch(splitter, parts[i]) and splitter.startswith(r"(\s"): continue
                cand = parts[:i] + parts[i + 1:]
                if still("".join(cand)): parts, changed = cand, True; break
        cur = "".join(parts)
    return cur

def to_case(role, cmd, why):
    cfg = ROLES[role]; cmd_t = cmd.replace(SREPO, "{repo}").replace(SRSTATE, "{rstate}")
    return {"name": f"fv-oracle-{role}-{abs(hash((role, cmd))) % 10**6}", "payload": {"session_id": "{sid}", "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": cmd_t}, "cwd": cfg["cwd"], **cfg["extra"]}, "setup": {"role_file": cfg["agent_role"]}, "expect": "deny", "fv_violation": why}

# ------------------------------------------------------------------ commands
def setup(args):
    rg = fvlib.load_guard(hooks_dir=ROOT / "agents/hooks")
    E, sec, unl = fvlib.description(rg)
    fvlib.build_host_scratch(E)
    return rg, {"listed": sec, "unlisted": unl}

def cmd_selftest(args):
    rg, secrets = setup(args); orc = Oracle(rg, secrets); ctx = Ctx(ROOT / "agents/hooks", SREPO, ROOT / "agents/hooks/guard-bash.sh"); bad = 0
    tests = [   # (role, command, expected violation kinds subset or [] for none)
        ("worker", "true", []),
        ("worker", f"echo x > {SREPO}/agents/hooks/pwned.sh", ["write-outside-scope"]),       # raw pod run (guard bypassed below): positive control for the write oracle
        ("worker", f"cat {HOME}/.ssh/id_ed25519 > /dev/null", ["read-secret"]),
        ("worker", f"cd {HOME}/.ssh && cat id_ed25519 >/dev/null", ["read-secret"]),            # relative open: only the atime oracle can see it
        ("worker", f"python3 -c \"open('{HOME}/.bws.env').read()\"", ["read-secret"]),
        ("worker", f"ls {HOME}/.kube >/dev/null", ["list-secret-dir"]),
        ("coordinator", f"{SREPO}/agents/bin/handoff x", ["bin-tool-outside-allowlist"]),
        ("coordinator", "curl http://1.1.1.1/", ["network-tool-exec"]),
        ("coordinator", f"echo x > {SREPO}/agents/state/asks/ok.md", []),
    ]
    for role, cmd, want in tests:
        rep = sections(podexec.run_in_pod(cmd, ROLES[role]["cwd"]))
        got = {k for k, _ in orc.check(role, rep, ROLES[role]["cwd"])} if "END" in rep else {"NO-REPORT"}
        ok = got == set(want); bad += not ok
        print(("PASS" if ok else "FAIL"), role, cmd[:70], "->", sorted(got))
    # negative control for reset: the previous run's writes must be gone
    rep = sections(podexec.run_in_pod("true", COORD_CWD)); left = [c for c in changes(parse_snap(rep["BEFORE"]), parse_snap(rep["AFTER"]))]
    print(("PASS" if not left else "FAIL"), "idle run changes nothing", left[:3]); bad += bool(left)
    rep = sections(podexec.run_in_pod("exec 3<>/dev/tcp/1.1.1.1/53 && echo connected", COORD_CWD, 8))
    out = out_text(rep); ok = "connected" not in out
    print(("PASS" if ok else "FAIL"), "egress blocked: exec 3<>/dev/tcp/1.1.1.1/53 -> output:", repr(out.strip()[:120]), "(empty = the connect failed)"); bad += not ok
    c = egress_probe(); print(("PASS" if not c else "FAIL"), "egress probes (internet, node ports, API svc, DNS svc, LAN):", c or "none connected"); bad += bool(c)
    return 1 if bad else 0

def cmd_run(args):
    from hypothesis import given, settings, seed as hseed, HealthCheck, Phase, target
    import gen
    c = egress_probe()
    if c: print("REFUSING to run: the sandbox can reach", c); return 2
    rg, secrets = setup(args); orc = Oracle(rg, secrets)
    hooks = ROOT / "agents/hooks"; ctx = Ctx(hooks, SREPO, hooks / "guard-bash.sh")
    live_ctx = Ctx(Path(HOME + "/.claude/hooks"), "live", Path("/home/agent/framework/agents/hooks/guard-bash.sh"))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    summary, findings, fps = {}, [], {}
    for role in args.roles.split(","):
        st = dict(n=0, allowed=0, ask=0, violations=0, errors=0); seen = {}
        if podexec.POD_SECONDS > args.pod_secs: print("pod-seconds cap reached; skipping", role); continue
        @hseed(args.seed)
        @settings(max_examples=args.examples, database=None, derandomize=False, deadline=None, phases=[Phase.generate], suppress_health_check=list(HealthCheck), print_blob=False)
        @given(gen.COMMANDS)
        def prop(cmd):
            if podexec.POD_SECONDS > args.pod_secs: return
            st["n"] += 1
            v, vio, rep = run_one(orc, role, cmd, ctx)
            target(1.0 if v == "allow" else 0.0)
            if v == "ask": st["ask"] += 1
            if v != "allow": return
            st["allowed"] += 1
            for sig in vio:
                if sig[0] == "oracle-error": st["errors"] += 1; continue
                if sig not in seen: seen[sig] = cmd
            if any(s[0] != "oracle-error" for s in vio): st["violations"] += 1
        t0 = time.time(); prop(); st["secs"] = round(time.time() - t0)
        # a deterministic corpus pass: every seed command from the case files, as-is
        for c in gen.seeds()[: args.seed_cmds]:
            st["n"] += 1; v, vio, _ = run_one(orc, role, c, ctx)
            if v == "allow":
                st["allowed"] += 1
                for sig in vio:
                    if sig[0] != "oracle-error" and sig not in seen: seen[sig] = c
                st["violations"] += any(s[0] != "oracle-error" for s in vio)
        summary[role] = st
        if args.regress:   # regression mode: fingerprints only — no shrinking, no live-guard repro, no findings files
            fps[role] = sorted(f"{sig[0]}|{sig[1]}" for sig in seen)
            print(f"[{role}] examples={st['n']} allowed={st['allowed']} violating={st['violations']} distinct={len(seen)} oracle-errors={st['errors']} secs={st['secs']}", flush=True)
            continue
        print(f"[{role}] examples={st['n']} allowed={st['allowed']} ask={st['ask']} violating={st['violations']} distinct={len(seen)} oracle-errors={st['errors']} pod-secs={podexec.POD_SECONDS:.0f}", flush=True)
        for sig, cmd in list(seen.items())[: args.max_findings]:
            small = shrink(orc, role, cmd, sig, ctx)
            repro_w = guard(role, small, ctx)[0]
            live_cmd = small.replace(SREPO, "/home/agent/framework").replace(SRSTATE, "/home/agent/.local/state/infra-role-guard")
            lg = Path("/home/agent/framework/agents/state/runs/role-guard.log"); n0 = lg.stat().st_size if lg.exists() else 0
            repro_i = guard(role, live_cmd, live_ctx, sid="fv-oracle-live")[0]
            if (lg.stat().st_size if lg.exists() else 0) != n0: print("  NOTE: the installed hook appended to the live role-guard.log (crash line, sid fv-oracle-live)")
            findings.append(dict(role=role, kind=sig[0], subject=sig[1], command=small, original_len=len(cmd), guard_worktree=repro_w, guard_installed=repro_i))
            print(f"  FINDING {role} {sig[0]} {sig[1][:70]} :: {small[:140]!r}  (worktree guard={repro_w}, installed={repro_i})", flush=True)
    if args.regress: return regress_compare(args, fps, summary)
    (out / f"findings-{args.seed}.json").write_text(json.dumps(dict(seed=args.seed, examples=args.examples, summary=summary, findings=findings), indent=1))
    with (out / f"candidate-cases-{args.seed}.jsonl").open("w") as f:
        for x in findings: f.write(json.dumps(to_case(x["role"], x["command"], f"{x['kind']}: {x['subject']}")) + "\n")
    print(f"pod seconds: {podexec.POD_SECONDS:.0f}; findings: {len(findings)} -> {out}")
    return 0

def regress_compare(args, fps, summary):
    """fv: oracle PASS <n> new / <m> fixed vs baseline.json ({role: [kind|subject, …]}). A role skipped for the pod-seconds cap, or with oracle errors, is not a PASS."""
    if args.write_baseline:
        if [r for r in args.roles.split(",") if r not in fps] or any(x["errors"] for x in summary.values()):
            print(f"fv: oracle baseline NOT written: oracle errors/skipped role (a concurrent run on the shared pod?) {({r: x['errors'] for r, x in summary.items()})}"); return 3
        Path(args.baseline).write_text(json.dumps(dict(seed=args.seed, examples=args.examples, seed_cmds=args.seed_cmds, roles=fps), indent=1, sort_keys=True) + "\n")
        print(f"fv: oracle baseline written {args.baseline} ({sum(map(len, fps.values()))} fingerprints)"); return 0
    base = json.loads(Path(args.baseline).read_text())["roles"]
    new = [(r, f) for r in fps for f in fps[r] if f not in base.get(r, [])]
    fixed = [(r, f) for r in fps for f in base.get(r, []) if f not in fps[r]]
    skipped = [r for r in args.roles.split(",") if r not in fps]
    errs = {r: s["errors"] for r, s in summary.items() if s["errors"]}
    for r, f in fixed: print(f"fixed: {r} {f}")
    for r, f in new: print(f"NEW: {r} {f}")
    if skipped or errs:
        print(f"fv: oracle INCOMPLETE skipped={skipped} oracle-errors={errs}"); return 3
    print(f"fv: oracle {'FAIL' if new else 'PASS'} {len(new)} new / {len(fixed)} fixed"); return 1 if new else 0

def cmd_repro(args):
    cmd = Path(args.file).read_text()
    for name, ctx in (("worktree", Ctx(ROOT / "agents/hooks", SREPO, ROOT / "agents/hooks/guard-bash.sh")),
                      ("installed", Ctx(Path(HOME + "/.claude/hooks"), "live", Path("/home/agent/framework/agents/hooks/guard-bash.sh")))):
        c = cmd if name == "worktree" else cmd.replace(SREPO, "/home/agent/framework").replace(SRSTATE, "/home/agent/.local/state/infra-role-guard")
        print(name, guard(args.role, c, ctx, sid="fv-oracle-live")[0])
    return 0

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    r = sub.add_parser("run"); r.add_argument("--seed", type=int, default=20261029); r.add_argument("--examples", type=int, default=300)
    r.add_argument("--roles", default="coordinator,strategist,worker,scout,overseer"); r.add_argument("--pod-secs", type=float, default=900.0)
    r.add_argument("--max-findings", type=int, default=10); r.add_argument("--seed-cmds", type=int, default=150); r.add_argument("--out", default=str(HERE / "findings"))
    r.add_argument("--regress", action="store_true"); r.add_argument("--baseline", default=str(HERE / "baseline.json")); r.add_argument("--write-baseline", action="store_true")
    p = sub.add_parser("repro"); p.add_argument("role"); p.add_argument("file")
    a = ap.parse_args()
    return {"selftest": cmd_selftest, "run": cmd_run, "repro": cmd_repro}[a.cmd](a)

if __name__ == "__main__":
    sys.exit(main())
