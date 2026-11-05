#!/usr/bin/env python3
"""handoff.py — is this handoff file OPEN? (80-coordinator-live §4, finding 2a). stdlib only.

  handoff.py check <path>          exit 0 = open, 1 = not (reason on stderr)
  handoff.py field <path> <key>    print one front-matter value of the MAIN blob (exit 1 if the handoff is not open)
  handoff.py lint <path|->...      exit 1 + the advice when a file (or stdin) spells a name H1 guards (handoff / ask text; review 13)

Open = the path resolves under $REPO/agents/state/handoffs/ ; the file is committed on `main` (git cat-file -e main:<rel>);
the MAIN blob's front matter has `status: open` and a `from:` equal to field 1 of star-ADJ / star-LORD whose title (field 2)
starts `* ADJ` / `* LORD`; that star's field 3 (the CLI session id) is the `session_id` of a registry entry agents/state/sessions/<pid>.json whose
pid is alive (no field 3 = not live; liveness is by id, never by title). attribution: the commit that ADDED the
file on main touches only that one file and its subject starts `handoff:` (agents/bin/handoff makes it so), and when `origin/main`
exists that commit is reachable from it.
Takeover (2026-11-04): `from:` may instead equal field 1 of star-ADJ.prev (the replaced ADJ star, written by agents/bin/star with the epoch it was saved on
line 2) while that is under 12 h old; liveness is then the CURRENT star-ADJ's session.
Env: AGENTS_REPO (default the live clone), HANDOFF_AGENTS_JSON=<file> substitutes the agents listing (tests).
A working-tree copy never counts: only the committed blob is read, so an overseer dropping a file in the clone proves nothing.
"""
import json, os, re, subprocess, sys, time
from pathlib import Path


DEADLINE = time.monotonic() + 9   # ONE budget shared by every git call _check makes (the hook timeout is 10 s; over it = block). Same shape as role-guard.py.


def left():
    return max(0.2, DEADLINE - time.monotonic())


def _run(args, **kw):
    """subprocess.run under the shared deadline; TimeoutExpired propagates to _check, which answers False ("timed out")."""
    return subprocess.run(args, timeout=left(), **kw)

DEAD = {"dead", "exited", "stopped", "closed", "archived"}

# Review 13 (80-review13): guard-bash H1 matches two literals (the no-sends rule) in any Bash command or worker prompt that also has a `>` or an
# interpreter in it. Prose that SPELLS them (a prohibition sentence) re-trips H1 when a worker prompt quotes the handoff, so handoff / ask text never does.
H1_RE = re.compile(r"notify[./]notify\b|second_phone")
H1_ADVICE = 'write "the broadcast service" and "the other device" (CLAUDE.md spells each name once, that is enough)'


def h1_refusal(text):
    """None when `text` is clean, else the one-line refusal naming the advice."""
    return f"refused: the text spells a name that H1 guards; {H1_ADVICE}" if H1_RE.search(text or "") else None


def repo():
    return Path(os.environ.get("AGENTS_REPO", "/home/agent/framework")).resolve()


def _rel(path, r):
    p = Path(path)
    if not p.is_absolute():
        p = r / p
    p = Path(os.path.normpath(str(p)))
    try:
        rel = p.relative_to(r / "agents/state/handoffs")
    except ValueError:
        raise ValueError(f"{path}: not under agents/state/handoffs/")
    if len(rel.parts) != 1 or not rel.name.endswith(".md"):
        raise ValueError(f"{path}: not a handoff file directly under agents/state/handoffs/")
    return f"agents/state/handoffs/{rel.name}"


def _front(text):
    m = re.match(r"---\n(.*?)\n---(\n|$)", text, re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            k, sep, v = line.partition(":")
            if sep:
                fm[k.strip()] = v.strip()
    return fm


PREV_WINDOW = 12 * 3600   # seconds star-ADJ.prev stays honoured after a takeover wrote it


def _prev(r):
    """star-ADJ.prev = the replaced star line, then a second line with the epoch seconds it was saved; None when absent, unreadable or older than 12 h."""
    try:
        ls = (r / "agents/state/sessions" / "star-ADJ.prev").read_text().splitlines()
        at = int(ls[1].strip())
        f = ls[0].split("\t")
    except (OSError, IndexError, ValueError):
        return None
    if not (0 <= time.time() - at <= PREV_WINDOW) or len(f) < 2 or not f[0].strip():
        return None
    return f


def _star(r, name):
    try:
        line = (r / "agents/state/sessions" / name).read_text().splitlines()[0]
    except (OSError, IndexError):
        return None
    f = line.split("\t")
    return f if len(f) >= 2 and f[0].strip() else None


def _agents():
    f = os.environ.get("HANDOFF_AGENTS_JSON")
    if f:
        return json.loads(Path(f).read_text())
    rows = []   # liveness from the session registry (session-start.sh writes <pid>.json): no `claude agents --json` inside a hook (2026-10-26 #12)
    for f in (repo() / "agents/state/sessions").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            pid = int(d.get("pid") or 0)
            alive = pid > 1 and Path(f"/proc/{pid}").exists()
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        rows.append({"sessionId": d.get("session_id"), "status": "idle" if alive else "dead"})
    return rows


def front_matter(path):
    """(frontmatter dict of the main blob, None) or (None, reason). Does every check except liveness-independent ones."""
    ok, why, fm = _check(path)
    return (fm, None) if ok else (None, why)


def _check_inner(path):
    r = repo()
    try:
        rel = _rel(path, r)
    except ValueError as e:
        return False, str(e), None
    g = ["git", "-C", str(r)]
    if _run(g + ["cat-file", "-e", f"main:{rel}"], capture_output=True).returncode != 0:
        return False, f"{rel}: not committed on main", None
    add = _run(g + ["log", "main", "--diff-filter=A", "--format=%H%x09%s", "--", rel], capture_output=True, text=True).stdout.strip().splitlines()
    if not add:
        return False, f"{rel}: no commit on main adds it", None
    sha, _, subj = add[-1].partition("\t")
    if not subj.startswith("handoff:"):
        return False, f"{rel}: the commit that added it is not a `handoff:` commit", None
    files = _run(g + ["show", "--name-only", "--format=", "--no-renames", sha], capture_output=True, text=True).stdout.split()
    if files != [rel]:
        return False, f"{rel}: the commit that added it touches other files", None
    for line in _run(g + ["log", "main", "--format=%H%x09%s", "--", rel], capture_output=True, text=True).stdout.strip().splitlines():
        c, _, sj = line.partition("\t")   # EVERY commit on main touching the file (edits, renames, deletes) is a single-file handoff commit
        fl = _run(g + ["show", "--name-only", "--format=", "--no-renames", c], capture_output=True, text=True).stdout.split()
        if not sj.startswith(("handoff:", "handoff closed:")) or fl != [rel]:
            return False, f"{rel}: commit {c[:8]} on main touches it but is not a single-file `handoff:` / `handoff closed:` commit", None
    if _run(g + ["rev-parse", "-q", "--verify", "refs/remotes/origin/main"], capture_output=True).returncode == 0 \
            and _run(g + ["merge-base", "--is-ancestor", sha, "origin/main"], capture_output=True).returncode != 0:
        return False, f"{rel}: the commit that added it is not on origin/main", None
    blob = _run(g + ["show", f"main:{rel}"], capture_output=True, text=True)
    fm = _front(blob.stdout)
    if fm.get("status") != "open":
        return False, f"{rel}: status is {fm.get('status', '(none)')!r}, not open", fm
    src = fm.get("from", "")
    if not src:
        return False, f"{rel}: no from: line", fm
    cli = []
    for name, tag in (("star-ADJ", "* ADJ"), ("star-LORD", "* LORD")):
        f = _star(r, name)
        if f and f[0].strip() == src and f[1].startswith(tag):
            cli.append(f[2].strip() if len(f) > 2 else "")
    if not cli:   # 2026-11-04: a takeover (agents/bin/star) saves the replaced ADJ star in star-ADJ.prev; its handoffs stay good for 12 h
        prev = _prev(r)
        cur = _star(r, "star-ADJ")
        if prev and prev[0].strip() == src and prev[1].startswith("* ADJ") and cur and cur[1].startswith("* ADJ") and len(cur) > 2:
            cli.append(cur[2].strip())   # liveness is the CURRENT adjutant's: the replaced session is gone by definition
    if not cli:
        return False, f"{rel}: from: {src} is not the session in star-ADJ / star-LORD", fm
    try:
        rows = _agents()
    except Exception as e:  # liveness unknown reads as not live (a broken check is closed)
        return False, f"{rel}: cannot list live sessions ({type(e).__name__})", fm
    live = any(c and isinstance(x, dict) and x.get("sessionId") == c and str(x.get("status", "")).lower() not in DEAD for x in rows for c in cli)
    if not live:
        return False, f"{rel}: the adjutant session is not live (star field 3 missing, or no live sessionId match)", fm
    return True, "", fm


def _check(path):
    try:
        return _check_inner(path)
    except subprocess.TimeoutExpired:
        return False, f"{path}: git check timed out (shared 9 s deadline)", None


def check(path):
    ok, why, _ = _check(path)
    return ok, why


def main(argv):
    if len(argv) >= 2 and argv[0] == "check":
        ok, why = check(argv[1])
        if not ok:
            print(why, file=sys.stderr)
        return 0 if ok else 1
    if len(argv) >= 3 and argv[0] == "field":
        ok, why, fm = _check(argv[1])
        if not ok:
            print(why, file=sys.stderr)
            return 1
        print(fm.get(argv[2], ""))
        return 0
    if len(argv) >= 2 and argv[0] == "lint":
        bad = 0
        for a in argv[1:]:
            try:
                why = h1_refusal(sys.stdin.read() if a == "-" else Path(a).read_text())
            except OSError as e:
                print(f"{a}: {e.strerror or e}", file=sys.stderr)
                return 2
            if why:
                print(f"{'stdin' if a == '-' else a}: {why}", file=sys.stderr)
                bad = 1
        return bad
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
