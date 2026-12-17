"""triage — who owns an open row, what category it is, and how long it has been idle (spec 80, 80-board-triage).

Shared by `agents/bin/board` (the Triage section, `--band`) and `agents/bin/rehydrate` so the three numbers
(waiting on the owner / in flight / idle >= 3 d) are computed once and agree everywhere. Stdlib only; never raises
into the caller for a missing git/activity file (the activity source just contributes nothing).

Input rows are plain dicts keyed like the overlord.md columns:
  initiative: id, spec, status, dispatched      ask: #, asked, initiative, what, answer

Owner:    an Open-initiatives row is the owner's when its status cell (markup stripped) has `the owner next:` or
          `Owner: the owner`; every Ask the owner row is the owner's by definition. Everything else is the framework's.
Category: agents/triage-map.tsv override (id<TAB>category) -> keyword on the id -> spec number (id prefix or spec
          cell) -> keyword on the row text -> "Other".
Last activity (newest of): the row's own last edit in overlord.md (one `git log -p -U0` + the uncommitted diff),
          a commit subject naming the id (`git log --all`, branches count), a commit touching briefs/<id>* or
          reports/<id>-*, an activity.tsv line for the id, a runs/<id>* file mtime, a dated spec-Log bullet naming
          the id; the opened date is the floor. Asks use only their own row edit + asked date.
"""
import datetime as dt, glob, os, re, subprocess

IDLE_DAYS = 3
CATEGORIES = ["Home & network", "Media", "Privacy & identity", "Records", "Recipes", "Framework", "Other"]
OWNER_RE = re.compile(r"(?:\bowner next\b|\bOwner:\s*the owner\b)", re.I)
# id-keyword rules first (so 20-proton-egress is Privacy, not Home), then spec number, then text keywords
ID_KEYWORDS = [
    ("Recipes", r"recipe|card|cookbook"),
    ("Records", r"record|bankfeed|ledger|budget|tax"),
    ("Privacy & identity", r"optout|proton|pocket-?id|privacy|selfhost|identity|passkey"),
    ("Media", r"jellyfin|plex|sonarr|radarr|sab|arr\b|shoko|romm|podcast|music|drop-share|bazarr|media"),
    ("Framework", r"hatchery|overlord|overmind|board|agent|strategist|tick|framework"),
]
SPEC_CATEGORY = {"10": "Home & network", "20": "Home & network", "50": "Home & network", "30": "Privacy & identity",
                 "40": "Media", "60": "Records", "70": "Framework", "80": "Framework", "00": "Framework"}
TEXT_KEYWORDS = [
    ("Recipes", r"recipe|card|cookbook|recipe submission"),
    ("Records", r"record|bankfeed|ledger|budget"),
    ("Privacy & identity", r"pocket id|optout|vpn|proton|passkey|opt-?out"),
    ("Media", r"jellyfin|plex|sonarr|radarr|sabnzbd|qbittorrent|prowlarr|shoko|romm|usenet|library"),
    ("Home & network", r"unifi|vlan|dns|nut\b|ups\b|mains|outage|home assistant|\bHA\b|door|samsung|frame|firewall|traefik"),
    ("Framework", r"classifier|settings\.json|hatchery|overlord|overmind|H7|H4|gate|hook"),
]


def is_owner(status):
    return bool(OWNER_RE.search(re.sub(r"[*`_]", "", status or "")))


def load_map(path):
    m = {}
    try:
        for l in open(path, encoding="utf-8"):
            l = l.rstrip("\n")
            if not l or l.startswith("# "):
                continue
            k, _, v = l.partition("\t")
            if k and v.strip() in CATEGORIES:
                m[k.strip()] = v.strip()
    except OSError:
        pass
    return m


def category(id_, spec, text, overrides=None):
    id_ = re.sub(r"[*`]", "", id_ or "").strip()
    if overrides and id_ in overrides:
        return overrides[id_]
    for cat, rx in ID_KEYWORDS:
        if re.search(rx, id_, re.I):
            return cat
    for src in (id_, re.sub(r"[*`]", "", spec or "").strip()):
        m = re.match(r"^(\d\d)(?:\b|-)", src)
        if m and m.group(1) in SPEC_CATEGORY:
            return SPEC_CATEGORY[m.group(1)]
    blob = " ".join([id_, spec or "", (text or "")[:300]])
    for cat, rx in TEXT_KEYWORDS:
        if re.search(rx, blob, re.I):
            return cat
    return "Other"


def parse_when(s, now):
    """`2026-10-19`, `2026-10-19 21:37`, or the board's short `10-22 10:14` (year from `now`, previous year if that is future)."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[ T~]+(\d{1,2}):(\d{2}))?", s or "")
    try:
        if m:
            return dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0), int(m.group(5) or 0))
        m = re.search(r"(?<![\d-])(\d{1,2})-(\d{2})(?:[ T~]+(\d{1,2}):(\d{2}))?(?![\d-])", s or "")
        if m:
            d = dt.datetime(now.year, int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), int(m.group(4) or 0))
            return d.replace(year=now.year - 1) if d > now + dt.timedelta(days=1) else d
    except ValueError:
        pass
    return None


def _git(repo, args, timeout=20):
    try:
        r = subprocess.run(["git", "-C", repo] + args, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def _ts(s):
    try:
        return dt.datetime.fromisoformat(s).replace(tzinfo=None)
    except ValueError:
        return None


def _norm(row):
    """A row with the owner tag and pipe-escapes removed, so tagging a row (or fixing an unescaped pipe) is not 'activity'."""
    row = re.sub(r"\*\*the owner next:\*\*[^.]*\.\s*", "", row)
    return re.sub(r"[\\*\s]", "", row)


def _changed_rows(diff_lines):
    """Yield (marker_index, key) for each `+|` row in a -U0 diff that is not just a re-tag of its `-|` twin."""
    minus = {}
    for n, l in enumerate(diff_lines):
        if l.startswith("-|"):
            minus[re.sub(r"[*`\s]", "", l[2:].split("|", 1)[0])] = _norm(l[1:])
    for n, l in enumerate(diff_lines):
        if l.startswith("+|"):
            k = re.sub(r"[*`\s]", "", l[2:].split("|", 1)[0])
            if k and minus.get(k) != _norm(l[1:]):
                yield n, k


def _since(now, days):
    """git `--since` value for a window of `days` ending at `now` (the caller's clock, not the wall clock; None = wall clock)."""
    return "--since=" + ((now or dt.datetime.now()) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


def row_edits(repo, state_rel="agents/state/overlord.md", days=60, now=None):
    """first-cell key (id or ask number) -> newest time a row starting with it was really changed (tag-only edits
    ignored). Committed history; `__dirty__` = keys changed in the uncommitted diff."""
    out = {}
    commits = []  # [(time, [diff lines])], newest first
    for l in _git(repo, ["log", "-p", "-U0", _since(now, days), "--format=@@@%cI", "--", state_rel], 30).splitlines():
        if l.startswith("@@@"):  # not "@@": that is a diff hunk header
            commits.append((_ts(l[3:]), []))
        elif commits:
            commits[-1][1].append(l)
    for t, lines in commits:
        for _, k in _changed_rows(lines):
            if t and k not in out:
                out[k] = t
    out["__dirty__"] = {k for _, k in _changed_rows(_git(repo, ["diff", "-U0", "HEAD", "--", state_rel]).splitlines())}
    return out


def commit_activity(repo, ids, days=60, now=None):
    """id -> newest commit time naming it in a subject (any branch) or touching briefs/<id>* / reports/<id>-*."""
    out = {}
    ids = [i for i in ids if i]
    for l in _git(repo, ["log", "--all", _since(now, days), "--format=@%cI%x09%s"], 30).splitlines():
        t, _, subj = l[1:].partition("\t")
        d = _ts(t)
        for i in ids:
            if d and i in subj and (i not in out or d > out[i]):
                out[i] = d
    cur = None
    for l in _git(repo, ["log", "--all", _since(now, days), "--format=@%cI", "--name-only", "--", "agents/state/briefs", "agents/state/reports"], 30).splitlines():
        if l.startswith("@"):
            cur = _ts(l[1:])
        elif l and cur:
            base = os.path.basename(l)
            for i in ids:
                if (base.startswith(i + ".") or base.startswith(i + "-")) and (i not in out or cur > out[i]):
                    out[i] = cur
    return out


def tsv_activity(path):
    out = {}
    try:
        for l in open(path, encoding="utf-8", errors="replace"):
            c = l.rstrip("\n").split("\t")
            d = _ts(c[0]) if len(c) > 2 else None
            if d and (c[2] not in out or d > out[c[2]]):
                out[c[2]] = d
    except OSError:
        pass
    return out


def runs_activity(runs, ids):
    out = {}
    for i in ids:
        ts = []
        for f in glob.glob(os.path.join(runs, glob.escape(i) + "*")):
            try:
                ts.append(os.stat(f).st_mtime)
            except OSError:
                pass
        if ts:
            out[i] = dt.datetime.fromtimestamp(max(ts))
    return out


def speclog_activity(repo, ids):
    out = {}
    for fn in glob.glob(os.path.join(repo, "roadmap/specs/*.md")):
        try:
            lines = open(fn, encoding="utf-8").read().split("\n")
            start = next(i for i, l in enumerate(lines) if l.strip() == "## Log")
        except (OSError, StopIteration):
            continue
        for l in lines[start + 1:]:
            if l.startswith("## "):
                break
            m = re.match(r"^\s*[-*]\s*(\d{4}-\d{2}-\d{2})", l)
            if not m:
                continue
            d = dt.datetime.strptime(m.group(1), "%Y-%m-%d")
            for i in ids:
                if i in l and (i not in out or d > out[i]):
                    out[i] = d
    return out


def compute(repo, inits, asks, now, state=None):
    """-> {"cards": [...], "counts": {"waiting","underway","idle"}}. Every card: kind ('ask'|'init'), key, id, owner
    ('the owner'|'framework'), category, opened (datetime|None), age, last (datetime|None), idle (days|None), idle_src."""
    now = now.replace(tzinfo=None)
    if not repo:  # fixture/--state run: no git, no spec logs — opened dates and activity.tsv/runs only
        return _compute(None, state, inits, asks, now)
    return _compute(repo, state or os.path.join(repo, "agents/state"), inits, asks, now)


def _compute(repo, state, inits, asks, now):
    
    overrides = load_map(os.path.join(repo, "agents/triage-map.tsv")) if repo else {}
    ids = [re.sub(r"[*`]", "", r["id"]).strip() for r in inits]
    edits = row_edits(repo, now=now) if repo else {"__dirty__": set()}
    dirty = edits.pop("__dirty__", set())
    commits = commit_activity(repo, ids, now=now) if repo else {}
    acts, runs = (tsv_activity(os.path.join(state, "activity.tsv")), runs_activity(os.path.join(state, "runs"), ids)) if state else ({}, {})
    logs = speclog_activity(repo, ids) if repo else {}
    cards = []

    def finish(c, srcs):
        srcs = [(t, n) for t, n in srcs if t]
        if c["opened"]:
            srcs.append((c["opened"], "opened"))
        t, n = max(srcs, key=lambda x: x[0]) if srcs else (None, "none")
        c["last"], c["idle_src"] = t, n
        c["idle"] = max(0, (now - t).days) if t else None
        c["age"] = max(0, (now - c["opened"]).days) if c["opened"] else None
        cards.append(c)

    for r in inits:
        i = re.sub(r"[*`]", "", r["id"]).strip()
        srcs = [(edits.get(i), "row edit"), (now if i in dirty else None, "row edit (uncommitted)"), (commits.get(i), "commit"),
                (acts.get(i), "activity.tsv"), (runs.get(i), "runs/"), (logs.get(i), "spec log")]
        finish({"kind": "init", "key": i, "id": i, "text": r["status"], "owner": "the owner" if is_owner(r["status"]) else "framework",
                "category": category(i, r.get("spec", ""), r["status"], overrides), "opened": parse_when(r.get("dispatched", ""), now)}, srcs)
    for r in asks:
        n = re.sub(r"[*`#\s]", "", r["#"])
        i = re.sub(r"[*`]", "", r["initiative"]).strip()
        finish({"kind": "ask", "key": "#" + n, "id": "#%s · %s" % (n, i), "text": r["what"], "owner": "the owner",
                "category": overrides.get("#" + n) or category(i, r["initiative"], r["what"], overrides),
                "opened": parse_when(r.get("asked", ""), now)}, [(edits.get(n), "row edit"), (now if n in dirty else None, "row edit (uncommitted)")])
    cnt = {"waiting": sum(c["owner"] == "the owner" for c in cards), "underway": sum(c["owner"] == "framework" for c in cards),
           "idle": sum(c["idle"] is not None and c["idle"] >= IDLE_DAYS for c in cards)}
    return {"cards": cards, "counts": cnt}
