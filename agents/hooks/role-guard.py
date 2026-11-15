#!/usr/bin/env python3
"""role-guard.py — PreToolUse + UserPromptSubmit hook: scope the live coordinator / strategist by mechanism (80-coordinator-live §4).
Stdlib only, no model logic. Cases: agents/eval/roles/cases.jsonl (`agents/bin/eval role-gates`). Role: claimed once from one of the
first three words of the first typed prompt (never a path, never a cross-session message; coordinator/strategist only when cwd is
~/sessions/roles/<role>), sticky in ~/.local/state/infra-role-guard/roles/<sid> (outside the repo, 2026-10-26); the registry (role file, star-COORD's 3rd field) beats $AGENT_ROLE
for coordinator/strategist. Only those two (and a coordinator's subagents) are scoped; every other session gets silence, a crash included
(unroled: allow; roled/starred: DENY + log, fail-closed), except that any set role but the adjutant/overmind may not write handoffs.
Bash = guard-bash.sh re-run with AGENT_ROLE=<role> (subagents: worker), relayed; then the coordinator ALLOWLIST (command names) and the
write-target layer. Review fixes 2026-10-25: allowlist, git allowlist, bin shape rules, claim cwd, subagents, secrets, session-start tools.
Env (tests): AGENTS_REPO ROLE_GUARD_STATE ROLE_GUARD_GUARD_BASH ROLE_GUARD_CEILING HANDOFF_AGENTS_JSON ROLE_GUARD_TEST_CRASH.
"""
import glob, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
REPO = Path(os.environ.get("AGENTS_REPO", "/home/agent/framework"))
RP = os.path.realpath(REPO)
REG = REPO / "agents/state/sessions"
RSTATE = os.environ.get("ROLE_GUARD_STATE", "/home/agent/.local/state/infra-role-guard")   # role files + the ceiling cache: no scoped role writes here
RSP = os.path.realpath(RSTATE)
ROLES = Path(RSTATE) / "roles"
DEADLINE = time.monotonic() + 9   # ONE budget shared by every subprocess this hook runs (the hook timeout is 10 s; over it = block)
WORDS = {"coordinator": "coordinator", "strategist": "strategist", "adjutant": "adjutant", "overlord": "adjutant", "overmind": "overmind"}
SCOPED = ("coordinator", "strategist")
SCRATCH = "/tmp/claude-agent/"
SPAWN_OK = {"scout", "worker", "verifier", "on-call", "security", "design-review", "researcher"}   # optimization + household-impact retired (proposal 9, review 13)
S = RP + "/agents/state"
COORD_WRITE = [S + p for p in ("/asks", "/briefs", "/status-requests.md", "/carry/coordinator.md", "/debriefs", "/sessions/topics.tsv",
                               "/sessions/held", "/scratch", "/evals/reviews", "/evals/reports")]
HOME = "/home/agent"
RP_BIN = Path(RP + "/agents/bin")
HERE = Path(__file__).resolve().parent
ROLES_DIR = HOME + "/sessions/roles"
SECRET_FRAGS = (".claude-code.env", ".bws.env", "/.ssh", ".credentials.json", ".kube/config", "/environ", "/etc/rancher", ".git-credentials", ".claude.json", "/run/user/1000/cc-socks")
SECRET_RE = re.compile(r"(?:~|/home/agent|\$HOME|\$\{HOME\})/\.(?:claude|config|kube|ssh)(?![A-Za-z0-9_-])")   # read 6 #10: ~/.claude ~/.config ~/.kube ~/.ssh, whole dirs
SECRET_PATHS = ["/var/lib/rancher", HOME + "/.claude-code.env", HOME + "/.bash_history", HOME + "/.bws.env", HOME + "/.ssh", HOME + "/.claude", HOME + "/.claude.json", HOME + "/.kube", HOME + "/.config", HOME + "/.git-credentials",
                "/etc/rancher", "/run/user/1000/cc-socks"]
SUB_DENY = [RP + "/agents/" + d for d in ("hooks", "bin", "lib", "eval")] + [RP + "/.claude", HOME + "/.claude", HOME + "/.jq", HOME + "/.config/git", RP + "/.git", HOME + "/.gitconfig",
            S + "/handoffs", S + "/ceiling.json", S + "/idle-guard.json", S + "/sessions", S + "/evals/reviews", ROLES_DIR, RSP,
            RP + "/hosts/node1/roles", RP + "/CLAUDE.md", "/home/agent/sessions/CLAUDE.md", "/home/agent/CLAUDE.md"]   # + the coordinator's context (read 5 G)
SUB_CP_DENY = [S + "/sessions", S + "/handoffs", S + "/ceiling.json", S + "/idle-guard.json", S + "/evals/reviews"]   # a subagent's commit-push: agents/state/** minus these
SESSION_TOOLS = {"mcp__ccd_session__start_session", "mcp__claude-code-remote__create_session"}
SEND_MCP = {"mcp__ccd_session_mgmt__send_message", "mcp__claude-code-remote__send_message"}   # the two session-to-session send tools (not a connector); every other mcp__* send stays denied
MCP_OK = {"mcp__ccd_session_mgmt__get_session", "mcp__ccd_session_mgmt__set_session_title", "mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up"}
MAIN_AGENTS = {"coordinator-tab", "strategist-tab"}   # agent_type of the main thread itself, not a subagent
STRAT_BIN = {"kread", "strategist", "rehydrate", "archive-state", "usage", "row", "commit-push", "strategist-heartbeat", "push", "drift", "act", "note-to-overmind", "star", "topics"}   # the live strategist's agents/bin tools (by path or bare name); everything else in agents/bin is denied to it (status-lock runs anything)
STRAT_ARGV = {"push": ["--channel asks [--dry-run] <text> <text> [<url>]"], "star": ["STRAT <sid> <text>", "--clear STRAT"],   # the live strategist's argv shapes (the rest of its names are unrestricted)
              "topics": ["digest <text>"], "row": ["append <id> <text>"]}
EXEMPT = {"", "interactive", "adjutant", "overmind"}   # may write handoffs
ARGV = {   # read 6 #4 (2026-10-26): the coordinator's agents/bin tools, each an EXACT argv allowlist — the whole argv matches one shape or
    # the call is denied. Tools with no safe shape are absent (status-lock runs anything; handoff is the adjutant's). Mirrored in agents/README.md.
    # Slots: <id> initiative id (<idd>: or `-`) · <n> integer · <text> one argument not starting with '-' · <url> one http(s) URL · <sid> session id ·
    # <kword>/<sel> kread words · <report>/<brief>/<handoff>/<carry> a file under agents/state/{reports,briefs,handoffs,carry}/ ·
    # <wt> ~/framework-wt/<id> · <repo> the repo path · <state> a path in the coordinator's write scope; `+` = one or more; [..] optional, in order.
    "rehydrate": [""],
    "sessions": [""],
    "board": ["--band"],
    "usage": ["report", "session", "plan"],
    "ceiling": ["[--live] [--json]"],
    "kread": ["get|describe|logs <kword> [<kword>] [-n <kword>] [-A] [-l <sel>] [--wide] [--tail <n>]"],
    "langet": ["<url>"],
    "verify": ["<report> --wt <wt>"],
    "merge": ["<id> --handoff <handoff>"],
    "dispatch": ["<id> <brief> --handoff <handoff> [--model sonnet|opus] [--turns <n>] [--budget <n>]"],
    "topics": ["list", "open <text> [<id>+] [--force]", "close|lock|unlock|digest <text>", "tag <id>", "hold <text> <text> <text>"],
    "row": ["add-initiative <id> <text> <text> sonnet|opus <text> <text>", "add-ask <n> <id> <text> <text>", "append <id> <text>"],
    "star": ["COORD <sid> <text>", "--clear COORD"],   # --clear: the tool itself refuses unless field 3 of star-COORD is the caller's sid (review 13)
    "act":["<idd> <text> [--undo <text>] [--proof <text>]"],
    "drift": ["<kword> <idd> <text>"],
    "note-to-overmind": ["<text>"],
    "commit-push": ["[-C <repo>] -m <text> <state>+", "[-C <repo>] <state>+ -m <text>"],
    "finish-notice": ["<id> --dry-run"],
    "strategist": ["run reconcile --debounce 30 --detach [--origin attended]", "drift", "alarms"],
    "push": ["--channel asks [--dry-run] <text> <text>"],
    "rotate": ["check <carry>"],
    "eval": ["role-gates"],
    "install": ["--check"],
}
BIN_OK = set(ARGV)
SUB_BIN_DENY = {"dispatch", "merge", "status-lock", "board", "star", "handoff", "role-ticket"}   # read 6 #9: never a subagent's, however invoked
READ_OK = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "jq", "sort", "uniq", "cut", "tr", "date", "echo", "printf", "test", "[", "true",
           "diff", "stat", "find", "basename", "dirname", "realpath", "sha256sum", "column", "tee"}
WRAP = {"sudo", "doas", "env", "nohup", "command", "exec", "builtin", "time", "nice", "ionice", "setsid", "stdbuf", "timeout", "xargs"}
INTERP = {"python", "python3", "bash", "sh", "zsh", "dash", "ksh", "perl", "node", "ruby", "php", "lua"}
TARGETS_ALL = {"rm", "touch", "mkdir", "rmdir", "unlink", "shred", "tee"}
DEST_LAST = {"cp", "ln", "install", "rsync", "mv"}
SEPS = {";", "&&", "||", "|", "&", "(", ")", ";;", "|&"}
REDIR = {">", ">>", ">|", "&>", "&>>", ">&", "<>"}
NOREAD = {"<", "<<", "<<<", "<&"}
SUB_READ_BIN = {"kread", "langet"}   # a non-worker subagent's agents/bin tools
INLINE = {"python": "cm", "bash": "c", "sh": "c", "zsh": "c", "dash": "c", "ksh": "c", "perl": "eE", "node": "ep", "ruby": "e", "php": "r", "lua": "e"}

CAP = "the live roles are over their daily cap (ceiling --live): finish what is running and ask the adjutant"
class Deny(Exception): pass

def deny(why): raise Deny(why)

def left(): return max(0.2, DEADLINE - time.monotonic())

def is_in(p, pre): return p == pre or p.startswith(pre.rstrip("/") + "/")

def star(name):
    try:
        f = (REG / name).read_text().splitlines()[0].split("\t")
        return [x.strip() for x in f] if f and f[0].strip() else None
    except (OSError, IndexError):
        return None

def tree_sid():  # unparseable payload: the registry entry of the nearest ancestor pid (as agents/lib/role.sh)
    pids, p = set(), os.getpid()
    try:
        while p > 1:
            pids.add(p)
            p = int(Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[1])
        for f in REG.glob("*.json"):
            d = json.loads(f.read_text())
            if d.get("pid") in pids and d.get("session_id"):
                return d["session_id"]
    except Exception:
        pass
    return None

def reg_cwd_under(sid, pre):
    try:
        for f in REG.glob("*.json"):
            d = json.loads(f.read_text())
            if d.get("session_id") == sid and is_in(os.path.realpath(str(d.get("cwd") or "/")), pre): return True
    except Exception:
        pass
    return False

def role_of(sid):  # the registry (role file, star-COORD) wins for coordinator/strategist; $AGENT_ROLE only when it resolves nothing scoped
    fr = ""
    if sid and re.fullmatch(r"[A-Za-z0-9._-]+", sid):
        for r in SCOPED:   # registered from a role folder = that role, whatever the first prompt said or the role file holds (2026-10-26 #7)
            if reg_cwd_under(sid, ROLES_DIR + "/" + r): return r
        try:
            v = (ROLES / sid).read_text().split()[0]
            fr = v if v in WORDS.values() else ""
        except (OSError, IndexError):
            pass
        s = star("star-COORD")
        if not fr and s and len(s) >= 3 and s[2] == sid and reg_cwd_under(sid, ROLES_DIR + "/coordinator"):
            fr = "coordinator"   # star-COORD alone proves nothing: the session must also be registered from the coordinator role folder
    return fr if fr in SCOPED else (os.environ.get("AGENT_ROLE", "").strip() or fr)

def log_crash(sid, role, exc):
    try:
        p = REPO / "agents/state/runs/role-guard.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.open("a").write(f"{time.strftime('%FT%T%z')}\tCRASH\t{sid}\t{role}\t{type(exc).__name__}: {str(exc)[:200]}\n")
    except Exception:
        pass

def emit_deny(why, event="PreToolUse"):
    msg = f"[role-guard] {why}"
    print(json.dumps({"decision": "block", "reason": msg} if event == "UserPromptSubmit" else
                     {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": msg}}))

def notice(text):
    t = f"[role-guard] {text}"
    print(json.dumps({"systemMessage": t, "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": t}}))

def resolve(p, cwd):
    p = os.path.expanduser(os.path.expandvars(str(p)))
    if "$" in p or "`" in p or not p:
        deny(f"cannot resolve the target {p!r} (variables and substitutions are not followed)")
    if not os.path.isabs(p):
        p = os.path.join(cwd or "/", p)
    return os.path.realpath(p)

GITMETA = {".git", ".gitmodules", ".gitattributes"}   # read 7 #2: a nested repo's config would run under every `git status`

def writable(role, p):
    if role != "other" and GITMETA & set(p.split("/")): return False
    if role == "ro":     # a coordinator's read-only subagent (scout, verifier, on-call, the reviewers): the Claude scratchpad and /tmp/claude-* only
        return p.startswith("/tmp/claude-") and not is_in(p, RP) and not any(is_in(p, x) for x in SUB_DENY)
    if role == "sub":    # a coordinator's worker: everywhere but the gate files, bin/lib/eval, git, the handoffs, the ceiling, sessions, reviews, role state
        return not any(is_in(p, x) for x in SUB_DENY)
    if role == "other":  # any other set role: everything but the handoffs and the role state
        return not (is_in(p, S + "/handoffs") or is_in(p, S + "/evals/reviews") or is_in(p, RSP))
    if not is_in(p, RP):  # the Claude scratchpad is the only place outside the repo
        return p.startswith(SCRATCH)
    if role == "coordinator":
        return any(is_in(p, x) for x in COORD_WRITE)
    rel = p[len(S) + 1:] if is_in(p, S) else None
    top = (rel or "").split("/")[0]
    if rel is None or rel in ("ceiling.json", "idle-guard.json", "overlord.md") or top in ("briefs", "sessions", "handoffs") or is_in(p, S + "/evals/reviews"): return False
    return rel == "carry/strategist.md" if top == "carry" else True

def check_path(role, p, cwd, what):
    if role != "other" and any(c in str(p) for c in "{*?["):
        deny(f"write target {p!r} contains a glob or brace character; name the file")
    try: rp = resolve(p, cwd)
    except Deny:
        if role == "other": return None   # an unresolvable target proves nothing about the handoffs
        raise
    if writable(role, rp):
        return rp
    hint = (" Use agents/bin/row / `strategist close` / `strategist status-log` (they run as processes, not path-checked)." if rp == S + "/overlord.md" and role == "strategist" else
            " Use agents/bin/row (the one writer of overlord.md)." if rp == S + "/overlord.md" else
            " Handoffs are the adjutant's: it cannot author what it acts on." if is_in(rp, S + "/handoffs") else "")
    deny(f"{role} may not {what} {rp} (outside its write scope).{hint}")

# review 13: `merge` trusts these tokens in a verify record as attended attribution (agents/lib/merge_attended.py); evals/reports/ is inside the coordinator's write
# scope, so the tokens are the adjutant's to write. WAIVER_LINE is the start of merge_attended.WAIVER_RE (a test pins the prefix): any line SHAPED like a waiver, matched
# per splitlines() line exactly as merge does (so \r, \x0b, \u2028 cannot hide one); the rest of the tokens are matched anywhere, a superset of merge's.
WAIVER_LINE = r"^\s*(?:[-*>]\s*)?waiver:"
WAIVER_RE = re.compile(WAIVER_LINE, re.I)
ATT_RE = re.compile(r"by\s+hand\b|by\s+the\s+adjutant\b|caller:\s*(?:adjutant|interactive)\b", re.I)
SCOPE_ATT = ("coordinator", "strategist", "sub", "ro")   # the live strategist (and a headless one: AGENT_ROLE=strategist) is scoped like the coordinator
def attended(t): return ATT_RE.search(t) is not None or any(WAIVER_RE.match(l) for l in t.splitlines())
def in_reports(p): return "/agents/state/evals/reports/" in p + "/" and (is_in(p, RP) or is_in(p, HOME + "/framework-wt"))
def attended_deny(): deny("verify-record attribution lines (`by hand`, `by the adjutant`, `caller: adjutant|interactive`, a `waiver:` line, bulleted or not) are the adjutant's to write; the coordinator, the strategist and their subagents record `caller: coordinator`")
def rec_text(p):   # a record's current text ("" when it does not exist); one too big to scan is denied
    if not os.path.isfile(p): return ""
    if os.path.getsize(p) > 2 ** 21: deny(f"{p} is too large to scan for attended attribution")
    return Path(p).read_text(errors="replace")
def owned_deny(p): deny(f"{p} carries attended attribution (by hand / by the adjutant / caller: adjutant|interactive / a waiver: line): an attended record belongs to the adjutant; re-run agents/bin/verify to get your own record")
def edit_result(cur, tin):   # the text an Edit / MultiEdit leaves behind, plus the new text itself (a token split over two edits is caught by the first term)
    eds = [tin] if tin.get("old_string") is not None or tin.get("new_string") is not None else [e for e in tin.get("edits") or [] if isinstance(e, dict)]
    new = []
    for e in eds:
        o, n = str(e.get("old_string") or ""), str(e.get("new_string") or "")
        cur = (cur.replace(o, n) if e.get("replace_all") else cur.replace(o, n, 1)) if o and o in cur else cur + "\n" + n
        new.append(n)
    return cur + "\n" + "\n".join(new)

EMBED_RE = re.compile(r"(?:^|[^\w\s])\s*(?:[-*>]\s*)?waiver:", re.I)   # a waiver line the command builds itself: sed 's/^/waiver: …/', awk "waiver: …"
def _esc(m):
    g = m.group(1)
    return {"n": "\n", "r": "\r", "v": "\x0b", "f": "\x0c"}[g] if g in "nrvf" else chr(int(g[1:], 16)) if g[0] in "xu" else chr(int(g, 8))
def unesc(w): return re.sub(r"\\(x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|[0-7]{3}|[nrvf])", _esc, w)   # what printf / echo -e / $'…' turn a word into
def attended_words(words):   # `echo 'waiver: …' >> record`, `printf 'ok\nwaiver: …' >> record`: the line is INSIDE a word, never at the start of the command text
    return any(attended(x) or EMBED_RE.search(x) for w in words for x in (w, unesc(w)))

def attended_write(cmd, segs, cwd, reps):   # the command text or any of its words, or a file it names (cp / cat src > dst, git show rev:path), carries a token: files in reps (the targets) are not sources
    if attended_words([w for seg in segs for w in seg]): return True
    texts = [cmd]
    for w in {w for seg in segs for w in seg}:
        if re.fullmatch(r"[A-Za-z0-9_.^~@{}/-]+:agents/state/evals/reports/[^\s]+", w):   # `git show <rev>:<record> > <record>`: the blob is the source
            r = subprocess.run(["git", "-C", RP, "cat-file", "-p", w], capture_output=True, text=True, errors="replace", timeout=left())
            texts.append(r.stdout[:2 ** 21])
            continue
        try: p = os.path.realpath(os.path.join(cwd or "/", os.path.expanduser(w)))
        except (ValueError, OSError): continue
        if p not in reps and not p.startswith(("/proc/", "/sys/", "/dev/")) and os.path.isfile(p) and os.path.getsize(p) <= 262144: texts.append(Path(p).read_text(errors="replace"))
    return any(attended(t) for t in texts)

def unattended_commit(base):   # commit-push, any roled caller: a record that carries a token and differs from main's blob is the adjutant's to commit
    fs = [base] if os.path.isfile(base) else [os.path.join(d, f) for d, _, fn in os.walk(base) for f in fn] if os.path.isdir(base) else []
    for f in fs[:2000]:
        if not in_reports(f) or not f.endswith(".md") or not is_in(f, RP): continue
        cur = rec_text(f)
        if not attended(cur): continue
        r = subprocess.run(["git", "-C", RP, "show", "main:" + os.path.relpath(f, RP)], capture_output=True, text=True, errors="replace", timeout=left())
        if r.returncode != 0 or r.stdout != cur:
            deny(f"commit-push of {f}: it carries attended attribution and differs from main's copy; an attended record is the adjutant's to commit (re-run agents/bin/verify for your own record)")

def split_unquoted_newlines(cmd):
    out, q, esc = [], None, False
    for ch in cmd:
        if esc:
            esc = False
            if ch == "\n": out.pop(); continue   # fv class 1: `sh\<nl> -c` is one word `sh` to the shell (line continuation), not `sh<nl>`
        elif ch == "\\" and q != "'": esc = True
        elif q: q = None if ch == q else q
        elif ch in "'\"": q = ch
        elif ch == "\n": ch = ";"
        out.append(ch)
    return "".join(out)

def strip_heredocs(cmd):
    out, delim = [], None
    for ln in cmd.split("\n"):
        if delim is not None:
            delim = None if ln.strip() == delim else delim
            continue
        out.append(ln)
        m = re.search(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", ln)
        delim = m.group(2) if m else None
    return "\n".join(out)

def segments(cmd):
    lex = shlex.shlex(split_unquoted_newlines(strip_heredocs(cmd)), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""   # `#` is an ordinary character: `echo a#; cmd` and `#x<newline>cmd` must not hide cmd
    segs = [[]]
    for t in lex:
        if t in SEPS: segs.append([])
        else: segs[-1].append(t)
    return [x for x in segs if x]

def split_redirects(seg):
    words, targets, i = [], [], 0
    while i < len(seg):
        t = seg[i]
        if (t in REDIR or t in NOREAD) and i + 1 < len(seg):
            if t in REDIR and not (t == ">&" and (seg[i + 1].isdigit() or seg[i + 1] == "-")): targets.append(seg[i + 1])
            i += 2
        else:
            words.append(t)
            i += 1
    return words, targets

KW = {"do", "then", "else", "elif", "if", "while", "until", "{", "}", "!"}   # fv class 3: `{ tee x; }` / `for …; do nice bash -c …` — the keyword is not the command
def unwrap(words):
    while words:
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in KW: words = words[1:]
        elif os.path.basename(words[0]) in WRAP:
            words = words[1:]
            while words and re.fullmatch(r"-.*|[0-9.]+[smhd]?|[A-Za-z_]\w*=.*", words[0]): words = words[1:]
        else: break
    return words

def nonopt(args):
    out, end = [], False
    for a in args:
        if end or not a.startswith("-") or a == "-":
            out.append(a)
        elif a == "--":
            end = True
    return out

def globbed(e):   # read 8 #1/#2: every expansion of every wildcard prefix (`~/.con*/gh/x` hits ~/.config even when x is absent)
    parts, out = os.path.normpath(e).split("/"), []
    for i, c in enumerate(parts):
        if any(ch in c for ch in "*?["): out += [os.path.realpath(g) for g in glob.glob("/".join(parts[:i + 1]) or "/")]
        if len(out) > 5000: deny("a wildcard expanding to more than 5000 paths is denied (name the files)")   # read 10 #4
    return out

HIST_RE = re.compile(r"(?:^|[/~\s'\"=])\.[A-Za-z]*_history\b")   # read 13 #1: dotfile shell history only, not get_history / test_history_*

def secret_text(x):
    return any(any(f in y for f in SECRET_FRAGS) or SECRET_RE.search(y) is not None or HIST_RE.search(y) is not None for y in (x, re.sub(r"/(\./)+|/{2,}", "/", x)))   # read 9 #1: /./ and //

def git_rule(args, cwd, ro=False):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args) and (resolve(args[i + 1], cwd) == RP or resolve(args[i + 1], cwd).startswith(HOME + "/framework-wt/")): i += 2   # read 13 #4: review a worker worktree
        elif args[i] in ("--no-pager", "--no-optional-locks", "-P"): i += 1
        else: deny(f"git option {args[i]} is denied for the coordinator (-C only with the repo or an framework-wt worktree; no -c, no --git-dir/--work-tree)")
    sub, rest = (args[i] if i < len(args) else ""), args[i + 1:]
    if sub in ("status", "log", "diff", "show", "rev-parse", "cat-file", "ls-files"):
        if any(a.startswith(("--output", "--ext-diff", "--textconv")) for a in rest):
            deny(f"git {sub} with a file-writing or external-program option is denied")
    elif sub == "branch":   # list only
        flags = [a for a in rest if a.startswith("-")]
        if any(a not in ("-a", "-r", "-v", "-vv", "-l", "--list", "--show-current", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--all", "--remotes", "--verbose", "--no-color", "--color")
               and not a.startswith(("--format=", "--sort=", "--abbrev=")) for a in flags):
            deny("git branch is list-only for the coordinator (no create/delete/move/force/upstream flags)")
        if [a for a in rest if not a.startswith("-")] and not any(a in ("-l", "--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at") for a in flags):
            deny("git branch <name> creates a branch: denied for the coordinator")
    elif sub == "fetch":
        pos = [a for a in rest if not a.startswith("-")]
        if ro or any(a not in ("--prune", "-q") for a in rest if a.startswith("-")) or pos not in (["origin"], ["origin", "main"]):
            deny("git fetch is only `git fetch [--prune|-q] origin [main]` for the coordinator")
    elif sub == "merge":
        if ro or sorted(rest) != ["--ff-only", "origin/main"]:
            deny("git merge is only `git merge --ff-only origin/main` for the coordinator (other merges go through agents/bin/merge)")
    else:
        deny(f"git {sub or '(none)'} is denied for the coordinator (allowed: status log diff show rev-parse cat-file ls-files branch(list) fetch merge --ff-only; commits go through agents/bin/commit-push)")

def read_rule(name, args, cwd):
    if name == "sort" and any(a.startswith(("--output", "--compress", "--files0")) or re.fullmatch(r"-[A-Za-z]*o.*", a) for a in args):
        deny("sort -o / --output / --compress-program is denied for the coordinator")
    if name == "jq" and any(a.startswith(("-L", "--library-path")) or re.search(r"\b(import|include|env|input_filename|\$__loc__|modulemeta)\b|\$ENV", a) for a in args):
        deny("jq modules (-L, import, include) are denied: jq would open a file the guard never sees")   # read 10 #1
    if name == "sort" and any(a.startswith(("--temporary-directory", "-T")) or re.fullmatch(r"-[A-Za-z]*T.*", a) for a in args): deny("sort -T is denied")   # read 10 #3
    if any(a in ("--dereference-recursive", "--follow", "-follow") or re.fullmatch(r"-[A-Za-z]*" + ("R" if name == "grep" else "L") + r"[A-Za-z]*", a)
           for a in args) and name in ("grep", "rg", "find"): deny(f"{name} following symlinks (-R/-L/--follow) is denied")   # read 11 #2
    if name == "uniq" and len([a for a in args if not a.startswith("-")]) > 1: deny("uniq <in> <out> writes a file: denied")
    if name == "date" and any(re.fullmatch(r"-[A-Za-z]*[sfr].*", a) or a.startswith(("--set", "--file", "--reference")) for a in args): deny("date -s/-f/-r is denied (date +FMT only)")
    if name == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fls") or a.startswith("-fprint") for a in args):
        deny("find -delete/-exec/-ok/-fprint*/-fls is denied for the coordinator")
    if name in ("grep", "rg") and any(a.startswith(("--pre", "--hostname-bin")) or (name == "rg" and (a == "--search-zip" or re.fullmatch(r"-[A-Za-z]*z[A-Za-z]*", a) is not None)) for a in args):
        deny(f"{name} with an external-program option is denied")
    for a in args:
        if a.startswith("-"): continue
        e = os.path.expanduser(a)
        if any(c in e for c in "*?["):
            if any(secret_text(h) for h in glob.glob(e)): deny("a glob that expands to a credential path is denied")
        elif name in ("grep", "rg"):
            d = os.path.realpath(os.path.join(cwd, e))
            if os.path.isdir(d) and any(is_in(sp, d) for sp in SECRET_PATHS): deny(f"recursive {name} over a directory containing credentials is denied")

def commit_push_check(args, cwd, coord):   # coord: True = coordinator, "strategist" = the live strategist, False = a subagent
    msg, paths, i, c = "", [], 0, None
    while i < len(args):
        a = args[i]
        if a == "-C" and i + 1 < len(args): c, i = args[i + 1], i + 2
        elif a in ("-w", "-m") and i + 1 < len(args):
            if a == "-m": msg = args[i + 1]
            i += 2
        elif a == "--": paths, i = paths + args[i + 1:], len(args)
        elif a.startswith("-"): deny(f"commit-push option {a} is not allowed here")
        else: paths, i = paths + [a], i + 1
    if msg.lstrip().lower().startswith("handoff"): deny("a commit message starting `handoff` is the adjutant's (agents/bin/handoff writes the only valid ones)")
    if c is not None and resolve(c, cwd) != RP: deny("commit-push -C must be the repo path here")
    for p in paths:   # read 7 #2: never record a nested repo (a submodule entry whose own .git config git would honour)
        b = resolve(p, RP)
        if GITMETA & set(b.split("/")) or (os.path.isdir(b) and any(GITMETA & set(d + f) for _, d, f in os.walk(b))):
            deny(f"commit-push of {b}: it is or contains .git/.gitmodules/.gitattributes")
    for p in paths:
        base = resolve(p, RP)   # paths are relative to the repo (commit-push runs git -C <repo>)
        if coord == "strategist" and (any(c in p for c in "*?[{") or any(is_in(x, base) for x in SUB_CP_DENY + [S + "/briefs", S + "/overlord.md"]) or (is_in(S + "/carry", base) and base != S + "/carry/strategist.md")):
            deny(f"commit-push path {p!r}: no glob characters, and no directory that contains handoffs/sessions/ceiling/reviews/briefs/other carry - name the files")
        if is_in(base, S + "/handoffs"): deny("commit-push of a path under agents/state/handoffs is the adjutant's")
        unattended_commit(base)   # review 13: coordinator, strategist and subagents alike
        if coord == "strategist":
            if not writable("strategist", base) or not is_in(base, S) or base == S or is_in(base, S + "/evals/reviews"):
                deny(f"commit-push path {base} is outside the strategist's write scope (agents/state/** minus overlord.md, ceiling.json, idle-guard.json, briefs/, sessions/, handoffs/, reviews, other carry)")
        elif coord and not writable("coordinator", base): deny(f"commit-push path {base} is outside the coordinator's write scope")
        if coord is True and is_in(base, S + "/evals/reviews") and (len(paths) != 1 or not msg.startswith("review:")):
            deny("a review file is committed alone with a `review:` subject (merge checks that attribution)")
        if not coord and (not is_in(base, S) or base == S or any(is_in(base, x) or is_in(x, base) for x in SUB_CP_DENY)):
            deny(f"a subagent's commit-push is agents/state/** only (not sessions/, handoffs/, ceiling.json, idle-guard.json, evals/reviews/): {base} — code reaches main through dispatch + merge")
    if not coord:   # no piggy-back: a subagent never pushes commits already waiting on local main
        r = subprocess.run(["git", "-C", RP, "rev-list", "--count", "origin/main..main"], capture_output=True, text=True, timeout=left())
        if r.returncode != 0 or r.stdout.strip() != "0":
            deny("local main is ahead of origin/main (or origin/main is unknown): a subagent's commit-push would push commits it did not make")

SLOT = {"id": r"[a-z0-9][a-z0-9._-]{0,79}", "idd": r"-|[a-z0-9][a-z0-9._-]{0,79}", "n": r"[0-9]{1,5}", "sid": r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",
        "kword": r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,252}", "sel": r"[A-Za-z0-9][A-Za-z0-9=!,._/-]{0,252}", "url": r"https?://[^\s'\"`$\\]{1,2000}"}
SLOT_DIR = {"report": "/reports", "brief": "/briefs", "handoff": "/handoffs", "carry": "/carry"}

def slot_ok(kind, a, cwd):
    if kind == "text": return a != "" and not a.startswith("-")
    if kind in SLOT: return re.fullmatch(SLOT[kind], a) is not None and ".." not in a
    if a.startswith("-") or not a: return False
    try: p = resolve(a, RP if kind in ("state", "brief", "handoff", "report", "carry") and not a.startswith(("/", "~")) else cwd)
    except Deny: return False
    if kind in SLOT_DIR: return os.path.dirname(p) == S + SLOT_DIR[kind] and p.endswith(".md")
    if kind == "wt": return os.path.dirname(p) == os.path.realpath(HOME + "/framework-wt") and re.fullmatch(SLOT["id"], os.path.basename(p)) is not None
    if kind == "repo": return p == RP
    if kind == "state": return writable("coordinator", p) and is_in(p, S)
    return False

def compile_shape(shape):   # -> [(optional, [alternatives-or-slot tokens], repeat)]
    out, opt = [], None
    for t in shape.split():
        if t.startswith("["): opt, t = [], t[1:]
        if opt is not None:
            end = t.endswith("]")
            opt.append(t.rstrip("]"))
            if end: out.append((True, opt)); opt = None
        else: out.append((False, [t]))
    return out

def tok_ok(t, a, cwd):
    t = t.rstrip("+")
    if t.startswith("<"): return slot_ok(t[1:-1], a, cwd)
    return a in t.split("|")

def match_shape(els, args, cwd):
    if not els: return not args
    opt, toks = els[0]
    def seq(i, k):   # match toks[k:] against args[i:], then the rest of the shape
        if k == len(toks): return match_shape(els[1:], args[i:], cwd)
        t = toks[k]
        if i >= len(args) or not tok_ok(t, args[i], cwd): return False
        if t.endswith("+"):   # one or more: greedy, backtracking
            j = i + 1
            while j < len(args) and tok_ok(t, args[j], cwd): j += 1
            return any(seq(m, k + 1) for m in range(j, i, -1))
        return seq(i + 1, k + 1)
    return seq(0, 0) or (opt and match_shape(els[1:], args, cwd))

def argv_ok(name, args, cwd):
    return any(match_shape(compile_shape(sh), args, cwd) for sh in ARGV.get(name, []))

def bin_rule(name, args, cwd="/"):
    if not argv_ok(name, args, cwd):
        deny(f"agents/bin/{name} {' '.join(args)[:120]!r} is not an allowed shape for the coordinator; allowed: " +
             " · ".join(f"{name} {sh}".strip() for sh in ARGV.get(name, [])) + " (agents/README.md, the argv table)")
    if name == "commit-push": commit_push_check(args, cwd, True)
    if name == "dispatch": dispatch_check(args)

def strat_cmd(words, cwd):   # the live strategist: git read-only, agents/bin by an allowlist of names, commits only through commit-push
    pw = unwrap(words)
    if not pw: return
    w0, args = pw[0], pw[1:]
    if os.path.basename(w0) in INTERP and args and not args[0].startswith("-"): w0, args = args[0], args[1:]   # `bash agents/bin/dispatch`
    name = os.path.basename(w0)
    if name == "kubectl": deny("the strategist may not run kubectl (any form); use agents/bin/kread <get|describe|logs> <resource>")
    if name in ("curl", "wget", "http", "https", "xh", "nc", "ncat", "ssh", "scp"): deny(f"{name}: no egress from the strategist role")
    if name == "git":
        return git_rule(args, cwd, True)
    p = resolve(w0, cwd) if "/" in w0 else None
    if p is not None:
        if os.path.dirname(p) != RP + "/agents/bin": return
        name = os.path.basename(p)
    elif name not in {x.name for d in (RP_BIN, HERE.parent / "bin") if d.is_dir() for x in d.iterdir()}: return   # a bare name that is no agents/bin tool is an ordinary command
    if name not in STRAT_BIN: deny(f"agents/bin/{name} is not on the strategist's tool list ({', '.join(sorted(STRAT_BIN))})")
    if name in STRAT_ARGV and not any(match_shape(compile_shape(sh), args, cwd) for sh in STRAT_ARGV[name]): deny(f"agents/bin/{name} {' '.join(args)[:100]!r} is not a shape the strategist may run; allowed: " + " · ".join(f"{name} {sh}" for sh in STRAT_ARGV[name]))
    if name == "strategist" and "run" in args: deny("the live strategist performs modes itself; `strategist run` is the headless/tick entry (use lint, arc, drift, alarms, close, status-log, heartbeat, push-brief)")
    if name == "commit-push": commit_push_check(args, cwd, "strategist")

def coord_cmd(words, cwd, ro=False):   # ro: a non-worker subagent: read tools and kread/langet only
    w0, args = words[0], words[1:]
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", w0): deny("environment prefixes (NAME=value) are denied for the coordinator")
    if "/" in w0:
        p = resolve(w0, cwd)
        if p == RP + "/agents/lib/role.sh": return
        if os.path.dirname(p) == RP + "/agents/bin" and os.path.basename(p) in (SUB_READ_BIN if ro else BIN_OK): return bin_rule(os.path.basename(p), args, cwd)   # read 7 #5: ro too
        deny(f"{w0} is not an allowed command (agents/bin/<tool> by path, agents/lib/role.sh, git, and read-only tools only)")
    if w0 == "git": return git_rule(args, cwd, ro)
    if w0 not in READ_OK: deny(f"{w0!r} is not on the coordinator's command allowlist (agents/bin tools by path, git (read), read-only tools)")
    read_rule(w0, args, cwd)

def expansion_check(cmd):   # read 5 A: a literal-path rule is blind to `${U}`, `{a,b}`; outside single quotes neither is allowed for coordinator/ro
    q = None
    for ch in cmd:
        if q == "'":
            q = None if ch == "'" else q
        elif ch == "'" and q is None: q = "'"
        elif ch == '"': q = None if q == '"' else '"'
        elif ch == "$" or (ch in "{}" and q is None):
            deny("parameter / brace expansion ($, { }) outside single quotes is denied for the coordinator and its read-only subagents")

LOG_BIN = {"drift", "act", "note-to-overmind"}   # review 13 #7: log tools whose message arguments are text, not commands

def log_msgs(name, a):   # -> the indexes of a log call's free-text arguments; None when the argv is not a plain call of it
    if name == "drift": return set(range(2, len(a))) if len(a) >= 3 else None
    if name == "note-to-overmind": return set(range(len(a))) if a else None
    if name != "act" or len(a) < 2: return None
    m = {1}
    for i in range(2, len(a), 2):
        if a[i] not in ("--undo", "--proof") or i + 1 >= len(a): return None
        m.add(i + 1)
    return m

def mask_log_calls(cmd, cwd):
    """(segments, text) with each message argument replaced by MSG when the WHOLE command is plain agents/bin/{drift,act,note-to-overmind}
    calls (no redirect, no heredoc; every message non-empty, not dash-led, inert: no $ ` \\); else None and every check reads the raw command.
    The substitution / expansion checks always read the raw text; only the pattern checks that would read a log message AS a command are skipped."""
    if "<<" in cmd: return None
    out = []
    for seg in segments(cmd):
        try: d = os.path.dirname(resolve(seg[0], cwd))
        except Deny: return None
        m = log_msgs(os.path.basename(seg[0]), seg[1:]) if os.path.basename(seg[0]) in LOG_BIN and "/" in seg[0] and not any(t in REDIR or t in NOREAD for t in seg) else None
        if m is None or not (d == RP + "/agents/bin" or (d.endswith("/agents/bin") and os.path.dirname(os.path.dirname(os.path.dirname(d))) == HOME + "/framework-wt")): return None
        if any(not seg[1 + i] or seg[1 + i].startswith("-") or re.search(r"[$`\\]", seg[1 + i]) for i in m): return None
        out.append([seg[0]] + ["MSG" if i in m else a for i, a in enumerate(seg[1:])])
    return (out, " ; ".join(" ".join(s) for s in out)) if out else None

# fv-guard-fixes (2026-10-29): deny the shapes the target extractor cannot see into, for every scoped role (anything but "other").
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
BRACE_RE = re.compile(r"\{[^{}]*(?:,|\.\.)[^{}]*\}")
SED_CMD_RE = re.compile(r"(?:^|[;{}\n])\s*(?:(?:\d+|\$|/(?:\\.|[^\\/])*/)(?:\s*,\s*(?:\d+|\$|/(?:\\.|[^\\/])*/))?\s*)?!?\s*[wWe](?![A-Za-z0-9_])")   # w/W/e as a command
SED_FLAG_RE = re.compile(r"(?:^|[;{}\n\s!])s(.)(?:\\.|(?!\1)[^\\])*\1(?:\\.|(?!\1)[^\\])*\1[0-9gpiImM]*[we]")                               # s///w file, s///e
XARGS_WRITERS = TARGETS_ALL | DEST_LAST | {"chmod", "chown", "truncate", "dd", "curl", "wget", "sed", "perl"}
def pname(w): return re.sub(r"[\d.]+$", "", os.path.basename(w.strip()))
PYOPT = {"-u", "-B", "-I", "-E", "-O", "-OO", "-s", "-S", "-q", "-b", "-bb"}   # python flags that take no argument and run nothing themselves
def interp_ok(n, args):   # an allowlist, not a scan: `<interp> <script> […]`, `python -m <module>`, a no-op flag cluster first, `--version`; everything else (-c, -e, -, -s, -o X, <(…), no argument) reads a program the guard cannot see
    if len(args) == 1 and args[0] in ("--version", "-V", "--help", "-h"): return True
    for a in args:
        if (n == "python" and a in PYOPT) or (n in SHELLS and re.fullmatch(r"-[abefhmnuvxCEHPTBkp]+", a)): continue
        return (a in ("-m", "-c") and n == "python") or (a != "" and not a.startswith(("-", "+", "<", "(", "/dev/", "/proc/")))
    return False

def shape_checks(words, prelude, cwd):
    """Scoped roles (not 'other'): an interpreter, eval or a stdin-fed program hides the whole command from the target extractor — deny the shape."""
    pos = [0] + [i + 1 for i, w in enumerate(words) if w in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(words)]
    for i in pos:
        n, args = pname(words[i]), words[i + 1:]
        if n in INTERP and not interp_ok(n, args): deny(f"{n} here would read its program from -c / a pipe / a heredoc / a redirect / a process substitution, which the guard cannot read: write a script file and run `{n} <script>`")
        if words[i] == "eval": deny("eval runs text the guard cannot read")   # the builtin only: agents/bin/eval is a path
        if words[i] in ("source", ".") and not (args and not args[0].startswith(("<", "(")) and any(is_in(os.path.realpath(os.path.join(cwd, os.path.expanduser(args[0]))), x) for x in (RP, HOME + "/framework-wt"))):
            deny(f"{words[i]} of a file outside the repo is denied")
    n, args = pname(words[0]), words[1:]
    if n == "sed":
        if any(a in ("-f", "--file") or a.startswith("--file=") or re.fullmatch(r"-[A-Za-z]*f.*", a) for a in args): deny("sed -f runs a script file the guard cannot read")
        for a in args:
            if not a.startswith("-") or a.startswith(("-e", "--expression")):
                t = a.split("=", 1)[1] if a.startswith("--expression=") else a[2:] if a.startswith("-e") and len(a) > 2 else a
                if SED_CMD_RE.search(t) or SED_FLAG_RE.search(t): deny("a sed script with a w / W / e command (or s///w, s///e) writes or runs outside the guard's view")
    if any(pname(w) == "xargs" for w in prelude):   # the targets come from stdin; unwrap stops at an option's argument (`-I {}`), so look at every word after xargs
        inplace = any(re.fullmatch(r"-[A-Za-z]*i\S*|--in-place\S*", w) for w in words)
        for w in words:
            if pname(w) in INTERP and not interp_ok(pname(w), words[words.index(w) + 1:]): deny(f"xargs feeding {pname(w)} with a program the guard cannot read")
            if pname(w) in (XARGS_WRITERS - {"sed", "perl"}) | SHELLS or (pname(w) in ("sed", "perl") and inplace): deny(f"xargs feeding {pname(w)}: its targets come from stdin, which the guard cannot see")

def bash_checks(role, cmd, cwd, ro=False):
    try: masked = mask_log_calls(cmd, cwd)
    except ValueError: masked = None   # unparseable: the segment loop below raises it as before
    text = masked[1] if masked else cmd
    if role != "other" and secret_text(text): deny("the command names a credential path (.bws.env, .ssh, .credentials.json, .kube/config, /proc/*/environ)")
    if role != "other":   # fv-guard-fixes: shlex does not decode ANSI-C quoting, so $'\x2f\x68…' hid a credential path from every literal check
        for m in re.finditer(r"\$'((?:[^'\\]|\\.)*)'", cmd):
            d = unesc(m.group(1))
            if secret_text(d) or any(is_in(os.path.realpath(os.path.expanduser(d)), sp) for sp in SECRET_PATHS): deny("an ANSI-C quoted word ($'…') decodes to a credential path")
    if role in ("sub", "ro") and "handoffs" in text: deny("a subagent's Bash may not name agents/state/handoffs")
    if role in ("sub", "ro") and re.search(r"\bgit\b[^;&|]*\bcommit\b", text): deny("a subagent commits only through agents/bin/commit-push")
    if role != "other" and re.search(r"DISPATCH_ROLE|MERGE_HANDOFF_PY", text): deny("DISPATCH_ROLE / MERGE_HANDOFF_PY are the dispatcher's and merge's own environment: denied here")
    if (role == "coordinator" or ro) and re.search(r"\$\(|`|[<>]\(", cmd): deny("command substitution and process substitution are denied for the coordinator")
    if role == "coordinator" or ro: expansion_check(cmd)
    segl, reps = (masked[0] if masked else segments(cmd)), set()
    cwds, cdunk = [cwd], False
    allc = "(" in cmd or re.search(r"\b(?:cd|pushd)\b[^;&|\n]*(?:;|\|\||\n|&(?!&)|\|(?!\|))", cmd) is not None
    def chk(t, what):   # a write target, resolved against every directory a `cd` earlier in the command could have left us in
        if role != "other" and cdunk and not os.path.isabs(os.path.expanduser(t)): deny(f"relative write target {t!r} after a cd to a path the guard cannot resolve")
        out = [check_path(role, t, c, what) for c in (cwds if allc else cwds[-1:])]   # a `( … )` subshell, or a cd not followed by &&, may or may not have moved us: check every directory; otherwise the last cd is where we are
        return out[-1]
    for seg in segl:
        if role != "other":   # read 7 #1: every word and redirect source, resolved (symlinks, ./, //, /proc/self/root) — not only the text
            pw = unwrap(split_redirects(seg)[0])
            recur = bool(pw) and os.path.basename(pw[0]) in ("diff", "grep", "rg", "tar", "zip", "cp", "rsync", "7z", "cpio", "scp")   # read 8 #2: tools that read a whole directory
            for w in seg:
                att = [w[k:] for k in range(2, len(w))] if re.fullmatch(r"-[A-Za-z0-9].+", w) else []   # read 9 #1: -fPATH
                for x in [w] + ([w.split("=", 1)[1]] if "=" in w else []) + att:
                    if not x or x.startswith("-") or "$" in x or "`" in x: continue
                    if BRACE_RE.search(x) and "/" in x and not re.search(r"\s", x): deny(f"brace expression in the path argument {x!r}: name each path")
                    try:
                        rxs = []
                        for c in cwds:   # every directory a cd could have left us in
                            e = os.path.join(c or "/", os.path.expanduser(x))
                            rxs += [os.path.realpath(e)] + (globbed(e) if any(ch in x for ch in "*?[") else [])   # read 8 #1: redirect globs too
                    except (ValueError, OSError): continue
                    for rx in rxs:
                        if any(is_in(rx, sp) for sp in SECRET_PATHS) or secret_text(rx): deny(f"{w!r} resolves to a credential path ({rx})")
                        if (role == "coordinator" or ro) and is_in(rx, HOME) and not is_in(rx, HOME + "/sessions"):   # read 10 #2: home is an allowlist
                            deny(f"{w!r} resolves to {rx}: the coordinator and its read-only subagents read only ~/sessions under home")
                        if (role == "coordinator" or ro) and is_in(rx, "/proc"): deny(f"{w!r} resolves under /proc (environ): denied for the coordinator and its read-only subagents")   # read 9 #2
                        if recur and os.path.isdir(rx) and any(is_in(sp, rx) for sp in SECRET_PATHS): deny(f"{pw[0]} over {rx}, which holds credentials, is denied")
        words, redirs = split_redirects(seg)
        for t in redirs:
            if not t.startswith("/dev/"):
                rp = chk(t, "redirect into")
                if rp and in_reports(rp): reps.add(rp)
        if (role == "coordinator" or ro) and words:
            if any(secret_text(w) for w in words): deny("an argument names a credential path")
            coord_cmd(words, cwd, ro)
        if role == "strategist" and words: strat_cmd(words, cwd)
        prelude = words
        words = unwrap(words)
        prelude = prelude[:len(prelude) - len(words)]
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        if role != "other":
            shape_checks(words, prelude, cwds[-1])
            if name == "popd": cdunk = True
            if name in ("cd", "pushd"):
                a0 = (nonopt(args) or [HOME])[0]
                if "$" in a0 or "`" in a0 or a0 == "-": cdunk = True
                else: cwds.append(os.path.realpath(os.path.join(cwds[-1], os.path.expanduser(a0))))
        if role in ("sub", "ro"):
            run = words[:2] if re.sub(r"[\d.]+$", "", name) in INTERP else words[:1]   # the program, or an interpreter's script
            if any(os.path.basename(w) == "install" and ("/" in w or is_in(os.path.realpath(cwd), RP + "/agents/bin") or "agents/bin" in cmd) for w in run):
                deny("agents/bin/install is not a subagent's (it rewrites ~/.claude/settings.json and the installed guard)")
            if name == "eval": deny("eval is denied for a coordinator's subagent")
            if re.sub(r"[\d.]+$", "", name) in INLINE and args and args[0].startswith("-") and args[0] != "--":
                deny(f"{name} with options ({args[0]}) is denied for a coordinator's subagent (run `{name} <script>`)")   # read 6 #9: bash -x / sh -x
            raw = [os.path.basename(w) for w in seg]
            for j, w in enumerate(seg):
                b = os.path.basename(w)
                if b in SUB_BIN_DENY and ("/" in w or w in run or (j and raw[j - 1] in WRAP | INTERP)):
                    deny(f"agents/bin/{b} is never a subagent's (dispatch, merge, status-lock, board, star, handoff)")
            if "xargs" in raw and any(b in SUB_BIN_DENY | {"commit-push", "install"} for b in raw[raw.index("xargs") + 1:]):
                deny("xargs running an agents/bin tool is denied for a coordinator's subagent")
            fl = INLINE.get(re.sub(r"[\d.]+$", "", name))
            if fl:
                for a in args:
                    if not a.startswith("-"): break
                    if re.fullmatch(r"-[A-Za-z]*[" + fl + r"][A-Za-z]*", a) or a in ("--eval", "--print", "--command"): deny(f"{name} with inline code is denied for a coordinator's subagent (write a script file)")
            if name == "commit-push": commit_push_check(args, cwd, False)
            elif len(run) > 1 and os.path.basename(run[1]) == "commit-push": commit_push_check(words[2:], cwd, False)
        if role == "other" and name == "commit-push" and any(is_in(os.path.realpath(os.path.join(RP, x)), S + "/evals/reviews") or
                                                             is_in(S + "/evals/reviews", os.path.realpath(os.path.join(RP, x))) for x in nonopt(args) if x != RP):
            deny("review files are the coordinator's (the reviewed party never commits its own review)")
        targets = []
        if name in TARGETS_ALL:
            targets = nonopt(args)
        elif name in ("chmod", "chown"):
            targets = nonopt(args)[1:]
        elif name == "truncate":
            targets = nonopt([a for j, a in enumerate(args) if not (j and args[j - 1] in ("-s", "--size"))])
        elif name in DEST_LAST:
            na = nonopt(args)
            tdir = [args[j + 1] for j, a in enumerate(args[:-1]) if a in ("-t", "--target-directory")]
            targets = tdir + (na if name == "mv" else na[-1:])
        elif name in ("sed", "perl") and any(re.fullmatch(r"-[A-Za-z]*i\S*|--in-place\S*", a) for a in args):
            na = nonopt(args)
            targets = na if any(a in ("-e", "-f") for a in args) else na[1:]
        elif name == "dd":
            targets = [a[3:] for a in args if a.startswith("of=")]
        elif name in ("curl", "wget"):
            targets = [args[j + 1] for j, a in enumerate(args[:-1]) if a in ("-o", "-O", "--output", "--output-document")]
        for t in targets:
            if t != "-" and not t.startswith("/dev/"):
                rp = chk(t, f"{name} into")
                if rp and in_reports(rp): reps.add(rp)
    if reps and role in SCOPE_ATT:
        for t in sorted(reps):
            if attended(rec_text(t)): owned_deny(t)   # every write shape, mv/rename and `git show rev:… > …` included: the target's CURRENT text decides
        if attended_write(cmd, segl, cwd, reps): attended_deny()

def dispatch_check(args):
    if spent(): deny(CAP)
    path = None
    for j, a in enumerate(args):
        if a == "--handoff" and j + 1 < len(args):
            path = args[j + 1]
        elif a.startswith("--handoff="):
            path = a.split("=", 1)[1]
    if not path:
        deny("agents/bin/dispatch needs --handoff <path> naming an open, committed handoff (the adjutant writes it)")
    fm = handoff_open(path)
    if not args or args[0].startswith("-") or fm.get("id") != args[0]:
        deny(f"the handoff's id: ({fm.get('id') or '(none)'}) is not the dispatched initiative ({args[0] if args else '(none)'}): a handoff authorises its own work only")

def guard_bash(raw_or_cmd, role, as_command=False):
    gb = os.environ.get("ROLE_GUARD_GUARD_BASH") or str(HERE / "guard-bash.sh" if (HERE / "guard-bash.sh").exists() else REPO / "agents/hooks/guard-bash.sh")
    inp = json.dumps({"tool_input": {"command": raw_or_cmd}}) if as_command else raw_or_cmd
    return subprocess.run([gb], input=inp, capture_output=True, text=True, env=dict(os.environ, AGENT_ROLE=role), timeout=left())
def spent():   # `ceiling --live`, cached ≤60 s in the role state dir (no scoped role or subagent can write there)
    cf = Path(RSTATE) / "ceiling-live"
    try:
        if time.time() - cf.stat().st_mtime <= 60: return cf.read_text().strip() != "ok"
    except (OSError, ValueError):
        pass
    cmd = os.environ.get("ROLE_GUARD_CEILING") or f"{REPO}/agents/bin/ceiling --live"
    try:
        res = subprocess.run(shlex.split(cmd), capture_output=True, timeout=min(left(), 6)).returncode != 0
    except Exception:
        return True  # a broken breaker is a closed breaker (and is not cached)
    try:
        cf.parent.mkdir(parents=True, exist_ok=True); cf.write_text("spent\n" if res else "ok\n")
    except OSError:
        pass
    return res

def _handoff():
    for d in (HERE, HERE.parent / "lib", REPO / "agents/lib"):   # installed copy beside the guard first, then the repo
        if (d / "handoff.py").exists():
            sys.path.insert(0, str(d)); break
    import handoff
    return handoff

def handoff_open(path):   # -> the open handoff's front matter (main blob)
    fm, why = _handoff().front_matter(path)
    if fm is None:
        deny(f"handoff refused: {why}")
    return fm

def agent_checks(role, tin):
    if role == "strategist": deny("the strategist spawns no subagents")
    typ = str(tin.get("subagent_type") or "")
    if typ not in SPAWN_OK:
        deny(f"subagent type {typ or 'general-purpose'!r} is denied for the coordinator (allowed: {', '.join(sorted(SPAWN_OK))})")
    if spent(): deny(CAP)
    prompt = str(tin.get("prompt") or "")
    hm = re.search(r"(?mi)^\s*handoff:\s*(\S+)", prompt)
    if typ in ("worker", "on-call"):
        if "GO ask #" in prompt:
            deny("a worker prompt carrying 'GO ask #' is denied: your-hand stays with the adjutant")
        norm = "\n".join(re.sub(r"^\s*(RUN:|[-*>$]|`+)\s*", "", ln).rstrip("`") for ln in prompt.splitlines())  # staged shapes sit after RUN: / bullets / fences
        r = guard_bash(prompt + "\n" + norm, "coordinator", as_command=True)
        if r.returncode == 2:
            deny("a worker prompt containing a your-hand shape is denied: your-hand stays with the adjutant (" + r.stderr.strip()[:120] + ")")
        if not hm:
            deny(f"a {typ} prompt must carry 'handoff: <path>' naming an open, committed handoff")
        fm = handoff_open(hm.group(1))
        im = re.search(r"(?mi)^\s*(?:initiative id|initiative|id):\s*(\S+)", prompt)
        if not im or fm.get("id") != im.group(1).strip("`"):
            deny(f"a {typ} prompt must carry 'id: <initiative>' equal to its handoff's id: ({fm.get('id') or '(none)'}): a handoff authorises its own work only")
    if typ == "researcher":   # read 6 #8: WebFetch is a send path — the researcher needs a handoff and carries no estate text
        if not hm: deny("a researcher prompt must carry 'handoff: <path>' naming an open, committed handoff (WebFetch is a send path)")
        fm = handoff_open(hm.group(1))
        im = re.search(r"(?mi)^\s*(?:initiative id|initiative|id):\s*(\S+)", prompt)
        if not im or fm.get("id") != im.group(1).strip("`"):
            deny(f"a researcher prompt must carry 'id: <initiative>' equal to its handoff's id: ({fm.get('id') or '(none)'})")
        body = "\n".join(ln for ln in prompt.splitlines() if not re.match(r"\s*handoff:", ln, re.I))
        if re.search(r"/home/agent/|192\.0\.2\.|infra\.example|\bkread\b", body, re.I):
            deny("a researcher prompt may carry no estate text (a /home/agent/ path, a 192.0.2. address, infra.example, kread output): it leaves on WebFetch")
    if typ == "design-review":
        dm = re.search(r"(?mi)^\s*design-review:\s*(\S+)", prompt)
        if dm: handoff_open(dm.group(1))
        elif hm:
            fm, why = _handoff().front_matter(hm.group(1))
            if fm is None: deny(f"handoff refused: {why}")
            if fm.get("review") != "design": deny("design-review runs only when the handoff says 'review: design' or the adjutant sends 'design-review: <path>'")
        else: deny("design-review needs 'handoff: <path>' with 'review: design', or 'design-review: <path>' from the adjutant")

def spawned(tp, to):   # an agent id this session spawned: <transcript dir>/<sid>/subagents/agent-<id>.jsonl
    if not tp or not re.fullmatch(r"a[0-9a-zA-Z-]{6,64}", to): return False
    t = Path(str(tp))
    return (t.parent / t.stem / "subagents" / f"agent-{to}.jsonl").is_file()

def message_checks(role, sid, tin, tp=None, tool="SendMessage"):
    mcp = tool != "SendMessage"   # the connector send_message tools (review 13): same recipient rule, session ids only (no subagent ids), the recipient is `session_id`
    tos = [t for t in (str(tin.get(k) or "").strip() for k in (("session_id", "to", "recipient") if mcp else ("to", "recipient"))) if t] or [""]   # every recipient field must pass
    body = tin.get("message", tin.get("content", tin.get("text", "")))
    body = body if isinstance(body, str) else json.dumps(body)
    up = {x for n in ("star-ADJ", "star-LORD", "star-MIND") for x in (star(n) or [])[0:3:2] if x}   # fields 1 and 3 = session ids; field 2 is a free-text title any session can set
    peer = {"strategist": "star-COORD", "coordinator": "star-STRAT"}.get(role)
    known = up | {x for x in (star(peer) or [])[0:3:2] if x} if peer else up
    for to in tos:
        is_agent = not mcp and role != "strategist" and (re.fullmatch(r"a[0-9a-f]{16}", to) is not None or spawned(tp, to))
        if to not in known and not is_agent:
            deny(f"{tool} recipient {to!r} is not the adjutant (star-ADJ/star-LORD), the overmind (star-MIND), the {'coordinator (star-COORD)' if role == 'strategist' else 'strategist (star-STRAT)'}{'' if mcp else ' or a subagent id'}")
    if role == "coordinator" and any(to in up for to in tos) and not body.lstrip().startswith("topic:"):
        f = ROLES / f"{sid}.topicmiss"
        try:
            ROLES.mkdir(parents=True, exist_ok=True)
            n = (int(f.read_text() or 0) if f.exists() else 0) + 1
            f.write_text(str(n))
        except Exception:
            n = 1  # fail-open: the topic: shape is not a judgment
        if n >= 2:
            deny("the first line of every message to the adjutant must start with 'topic: <square> <name> · <kind>' (second miss this session)")
        notice("a message to the adjutant should start with 'topic: <square> <name> · <kind>'; the next miss is denied")
        sys.exit(0)
def first_three(prompt):
    ks = [w.strip(".,:;!?\"'()[]").lower() for w in prompt.split()[:3]]
    return next((WORDS[k] for k in ks if k in WORDS), "")

PEER_RE = re.compile(r"\s*(Another Claude session sent a message:\s*)?<cross-session-message[\s>]")   # CCR send_message (from-session=), local SendMessage and the bridge (from=)
NEUTRAL_RE = re.compile(r"\s*(Another Claude session sent a message:\s*)?<(task-notification|agent-message)[\s>]")   # a background-task notice / subagent hand-back: the owner still reads the tab, so neither peer nor typed

def note_driver(sid, prompt):   # reader rule (M5): record whether the latest prompt was a peer's; any failure leaves the state alone and the ask allowed
    try:
        if not SID_OK(sid) or NEUTRAL_RE.match(prompt): return
        f = ROLES / f"{sid}.peer"
        if PEER_RE.match(prompt): ROLES.mkdir(parents=True, exist_ok=True); f.write_text("1")
        else: f.unlink(missing_ok=True)
    except Exception: pass

def SID_OK(sid): return bool(sid) and re.fullmatch(r"[A-Za-z0-9._-]+", sid) is not None

def peer_driven(sid):
    try: return SID_OK(sid) and (ROLES / f"{sid}.peer").exists()
    except Exception: return False

def on_prompt(payload, sid):
    prompt = str(payload.get("prompt") or "")
    note_driver(sid, prompt)   # first, so a role_of failure cannot leave a stale peer flag
    role = role_of(sid)
    if not role and sid and re.fullmatch(r"[A-Za-z0-9._-]+", sid) and not PEER_RE.match(prompt) and not NEUTRAL_RE.match(prompt):
        seen = ROLES / f"{sid}.seen"
        if not seen.exists():
            ROLES.mkdir(parents=True, exist_ok=True)
            seen.write_text("1")
            role = first_three(prompt)
            if role in SCOPED and not is_in(os.path.realpath(payload.get("cwd") or "/"), ROLES_DIR + "/" + role): role = ""   # claimed only from its own folder
            for r in SCOPED:   # read 5 R3: a role-folder session's role file is written whatever its first prompt says (registry tampering cannot unscope it)
                if is_in(os.path.realpath(payload.get("cwd") or "/"), ROLES_DIR + "/" + r): role = r
            if role: (ROLES / sid).write_text(role + "\n")
    if role in WORDS.values(): print(f"[role-guard] role={role}")   # headless AGENT_ROLE values (overseer, eval…) stay silent

def on_tool(payload, sid, role, sub=False):
    tool, tin, cwd = payload.get("tool_name", ""), payload.get("tool_input"), payload.get("cwd") or "/"
    if not isinstance(tin, dict): raise ValueError("tool_input is not an object")
    ro = sub and payload.get("agent_type") != "worker"   # a coordinator's non-worker subagent: the read allowlist, scratch-only writes
    wr = "ro" if ro else "sub" if sub else role
    if tool in SESSION_TOOLS:
        deny("starting sessions is denied: JOB sessions are the adjutant's to start (ask the adjutant)")
    if tool == "Read":
        fp = str(tin.get("file_path") or "")
        if secret_text(fp) or secret_text(os.path.realpath(os.path.expanduser(fp))): deny("reading a credential path is denied")
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        rp = check_path(wr, tin.get("file_path") or tin.get("notebook_path") or "", cwd, "write")
        if wr in SCOPE_ATT and rp and in_reports(rp):
            cur = rec_text(rp)
            if attended(cur): owned_deny(rp)   # an attended record belongs to the adjutant, whatever the edit says
            res = tin.get("content") if tool == "Write" else tin.get("new_source") if tool == "NotebookEdit" else edit_result(cur, tin)
            if attended(str(res or "")): attended_deny()
    elif tool in ("Grep", "Glob"):
        vals = [str(tin.get(k) or "") for k in (("path", "glob") if tool == "Grep" else ("path", "pattern"))]
        if any(secret_text(v) or (v and secret_text(os.path.realpath(os.path.expanduser(v)))) for v in vals): deny(f"{tool} naming a credential path is denied")
        d = os.path.realpath(os.path.join(cwd, os.path.expanduser(vals[0]))) if vals[0] else ""
        if tool == "Grep" and d and os.path.isdir(d) and any(is_in(sp, d) for sp in SECRET_PATHS): deny("Grep over a directory containing credentials is denied")
    elif tool == "Bash":
        cmd = str(tin.get("command") or "")
        r = guard_bash(json.dumps(payload), "worker" if sub else role)
        if r.returncode not in (0, 2): deny(f"guard-bash failed (exit {r.returncode}); denied")
        if r.returncode == 2 or re.search(r'"(permissionDecision|decision)"\s*:\s*"(deny|ask|block)"', r.stdout):   # only a deny/ask/exit 2 ends the check; an allow falls through
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            sys.exit(r.returncode)
        try:
            bash_checks(wr, cmd, cwd, ro)
        except ValueError as e:  # shlex could not parse it
            deny(f"unparseable command ({e}); the {role} runs only commands this guard can read")
    elif tool in ("WebFetch", "WebSearch") and payload.get("agent_type") != "researcher":
        deny(f"{tool} is the researcher's only (a URL is a send path)")
    elif tool in SEND_MCP:   # review 13: the reply path to the adjutant / peer, under SendMessage's recipient rule; never a subagent's
        if sub: deny(f"{tool} is the live session's only: a subagent reports to its parent, not to another session")
        message_checks(role, sid, tin, None, tool)
    elif tool.startswith("mcp__") and tool not in MCP_OK:
        deny(f"{tool} is not on the coordinator's MCP allowlist (connectors are send paths)")
    elif sub:
        return   # a subagent's other tools are its own business
    elif tool in ("Agent", "Task"):
        agent_checks(role, tin)
    elif tool == "SendMessage":
        message_checks(role, sid, tin, payload.get("transcript_path"))
    elif tool == "AskUserQuestion":
        deny("AskUserQuestion is denied: the owner does not read this session; route it to the adjutant as a judgment: line")
    elif tool == "mcp__ccd_turn__wrap_up" and str(tin.get("ask") or "").strip():
        deny("wrap_up with an ask is denied: the owner does not read this session; route it to the adjutant")

def on_other(payload, cwd):   # any other set role: silence, except the handoffs are not theirs to write
    tool, tin = payload.get("tool_name", ""), payload.get("tool_input")
    if not isinstance(tin, dict): return
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        check_path("other", tin.get("file_path") or tin.get("notebook_path") or "", cwd, "write")
    elif tool == "Bash" and re.search(r"hand|review|commit-push", str(tin.get("command") or "")):
        try: bash_checks("other", str(tin.get("command")), cwd)
        except ValueError: pass

def run(raw):
    if os.environ.get("ROLE_GUARD_TEST_CRASH"):
        raise RuntimeError("injected crash")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("payload is not an object")
    sid = payload.get("session_id")
    if payload.get("hook_event_name") == "UserPromptSubmit":
        return on_prompt(payload, sid)
    role = role_of(sid)
    if payload.get("tool_name") == "AskUserQuestion" and role not in SCOPED and role not in EXEMPT - {""} and peer_driven(sid):
        deny("AskUserQuestion is denied: this session is being driven by a peer and the owner is not reading this tab. Write the question as an ask (agents/state/asks/) or send it to the adjutant, and carry on with what you can do")
    if role in SCOPED:
        at, aid = payload.get("agent_type"), payload.get("agent_id")
        on_tool(payload, sid, role, sub=role == "coordinator" and bool(aid or (at and at not in MAIN_AGENTS)))
    elif role not in EXEMPT:
        on_other(payload, payload.get("cwd") or "/")

def main():
    raw = sys.stdin.read()
    try:
        run(raw)
    except Deny as d:
        emit_deny(str(d))
    except SystemExit:
        raise
    except BaseException as e:
        sid, role = None, os.environ.get("AGENT_ROLE", "")
        try:
            m = re.search(r'"session_id"\s*:\s*"([^"]+)"', raw)
            sid = m.group(1) if m else tree_sid()
            role = role_of(sid)
        except BaseException:
            pass
        if role in SCOPED:
            log_crash(sid, role, e)
            emit_deny(f"CRASH in the role guard ({type(e).__name__}); denied because this session is a {role}",
                      "UserPromptSubmit" if '"UserPromptSubmit"' in raw else "PreToolUse")
    sys.exit(0)

if __name__ == "__main__":
    main()
