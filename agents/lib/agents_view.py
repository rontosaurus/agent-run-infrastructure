"""agents_view — who is working, on what, and what it costs (initiative 80-board-band round 2).

Builds the `agents` object that `agents/bin/board` puts in board.json and in the small agents.json the band polls.
It is a PROJECTION of data that already exists; it invents no ledger and never retains or emits message text:

  ~/.claude/sessions/<pid>.json          live app/CLI sessions: name, status, statusUpdatedAt, startedAt, pid, sessionId, kind
                                         (only those keys are read — the sibling *.key files are never opened)
  ~/.claude/projects/<proj>/<sid>.jsonl  transcripts; <sid>/subagents/agent-*.jsonl (+ .meta.json) the subagents
  agents/state/runs/<id>.pid|.json       dispatched overseers (live pid, no 'finished'); <id>-<ts>.jsonl first line -> session id
  agents/bin/usage                       the parsing (parse_line/counters), pricing (cost/price_for), role (classify), plan (plan_data)

From a transcript line only these fields leave the parser: timestamp, model and the usage counters (usage.parse_line);
from a subagent's .meta.json only agentType, description (the 3-5 word label), toolUseId, finished. Prompts, tool
inputs/outputs and file paths are never read into the result. DESKTOP sessions are not visible (they are not on node1).

Cost control: transcripts are multi-MB. `Index` keeps, per file, the byte offset it has parsed to and one compact row per
API message; a refresh stats every candidate file and parses only the bytes appended since the last run (a steady-state
tick reads a few KB). The index is a cache outside agents/state; deleting it costs one cold parse of the last 36 h.
"""
import datetime as dt, glob, importlib.machinery, importlib.util, json, os, re, time

HORIZON_H = 36          # files untouched for longer are ignored (and dropped from the index)
SUB_HOURS = 24
SUB_CAP = 30
RUNNING_FRESH_S = 600   # a subagent with no 'finished' flag counts as running while its transcript moved this recently
BUSY_FRESH_S = 120      # an overseer transcript written this recently = busy
INDEX_VERSION = 1
TS_RE = re.compile(r'"timestamp":"([^"]+)"')
SID_RE = re.compile(r'"session_id"\s*:\s*"([0-9a-f-]{36})"')
TITLE_ROLE = re.compile(r"^\W*(ADJ|LORD|MIND|JOB|SWEEP|COORD|STRAT)\b", re.I)
HEADLESS = ("coordinate", "strategist")  # run-stream prefixes of the headless framework roles (80-band-adjutant, 2026-10-25)
ZERO = lambda: {"in": 0, "out": 0, "cache_read": 0, "cache_write": 0}


CODE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this file lives in


def load_usage(projects=None, state=None):
    """agents/bin/usage of THIS checkout as a module (no .py suffix; its CLI is behind __main__) — imported, not copied.
    `repo` elsewhere is the state root (the main clone), which may not carry this code yet."""
    repo = CODE_ROOT
    path = os.path.join(repo, "agents/bin/usage")
    loader = importlib.machinery.SourceFileLoader("usage_mod", path)
    spec = importlib.util.spec_from_loader("usage_mod", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    if projects:
        mod.PROJECTS = type(mod.PROJECTS)(projects)
    prices = os.path.join(repo, "agents/eval/prices.json")
    if os.path.exists(prices):
        mod.PRICES = type(mod.PRICES)(prices)
    if state:
        mod.STATE = type(mod.STATE)(state)
        mod.LEDGER = mod.STATE / "usage.tsv"
    return mod


def mtime(p):
    """A transcript can vanish between the glob and the stat (pruning): that file is simply not there."""
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def epoch(ts):
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


class Index:
    """path -> {ino, size, off, first, msgs{mid:[epoch,model,in,w5,w1,read,out]}, last:[epoch,model,ctx], errs[], role...}"""

    def __init__(self, path, usage):
        self.path, self.u = path, usage
        self.files, self.dirty = {}, False
        self.stats = {"files": 0, "parsed": 0, "bytes": 0}
        try:
            d = json.load(open(path))
            f = d.get("v") == INDEX_VERSION and d.get("files")
            need = {"ino", "size", "off", "first", "msgs", "last", "errs"}
            if isinstance(f, dict) and all(isinstance(v, dict) and need <= v.keys() and isinstance(v["msgs"], dict) for v in f.values()):
                self.files = f          # a valid-JSON file of the wrong shape is ignored like a corrupt one (cold parse)
        except (OSError, ValueError, AttributeError):
            pass

    def refresh(self, paths):
        keep = set(paths)
        for p in list(self.files):
            if p not in keep:
                del self.files[p]; self.dirty = True
        for p in paths:
            self._update(p)
        self.stats["files"] = len(paths)

    def _update(self, p):
        try:
            st = os.stat(p)
        except OSError:
            return
        e = self.files.get(p)
        if e is None or e["ino"] != st.st_ino or st.st_size < e["off"]:
            e = self.files[p] = {"ino": st.st_ino, "size": 0, "off": 0, "first": 0.0, "msgs": {}, "last": [0.0, "", 0], "errs": []}
        e["mtime"] = st.st_mtime
        if st.st_size == e["off"]:
            return
        try:
            with open(p, "rb") as fh:
                fh.seek(e["off"])
                chunk = fh.read(st.st_size - e["off"])
        except OSError:
            return
        cut = chunk.rfind(b"\n") + 1            # only whole lines: a half-written tail line is re-read next time
        if not cut:
            return
        self.stats["parsed"] += 1; self.stats["bytes"] += cut
        for line in chunk[:cut].decode("utf-8", "replace").split("\n"):
            if not line:
                continue
            if not e["first"]:
                m = TS_RE.search(line)
                if m:
                    e["first"] = epoch(m.group(1))
            if '"is_error":true' in line or '"is_error": true' in line:
                self._errs(e, line)
            r = self.u.parse_line(line)          # malformed or irrelevant lines -> None, never an exception
            if not r:
                continue
            mid, (ts, _sid, model, _ver, usage) = r
            c = self.u.counters(usage)
            t = epoch(ts)
            e["msgs"][mid] = [t, model, c["input"], c["cache_write_5m"], c["cache_write_1h"], c["cache_read"], c["output"]]
            if t >= e["last"][0]:
                e["last"] = [t, model, c["input"] + c["cache_read"] + c["cache_write_5m"] + c["cache_write_1h"]]
        e["off"], e["size"] = e["off"] + cut, st.st_size
        self.dirty = True

    @staticmethod
    def _errs(e, line):
        try:
            ev = json.loads(line)
            blocks = (ev.get("message") or {}).get("content")
            for b in blocks if isinstance(blocks, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error") and b.get("tool_use_id"):
                    if b["tool_use_id"] not in e["errs"]:
                        e["errs"].append(str(b["tool_use_id"])[:64])
        except (ValueError, AttributeError):
            pass

    def save(self):
        if not self.dirty:
            return
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        tmp = "%s.tmp.%d" % (self.path, os.getpid())
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)   # 0600 from creation, never through a symlink
        with os.fdopen(fd, "w") as fh:
            json.dump({"v": INDEX_VERSION, "files": self.files}, fh, separators=(",", ":"))
        os.replace(tmp, self.path)


def short_model(m):
    return re.sub(r"^claude-", "", m or "") or "?"


def clean(s, n=80):
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def iso(t):
    return dt.datetime.fromtimestamp(t).astimezone().strftime("%Y-%m-%dT%H:%M:%S") if t else ""


def totals(u, prices, msgs, since=0.0):
    """-> tokens dict, usd, unpriced for the messages at or after `since` (unpriced: some model has no row in prices.json)."""
    tok, usd, unpriced = ZERO(), 0.0, False
    for t, model, i, w5, w1, rd, out in msgs.values():
        if t < since:
            continue
        tok["in"] += i; tok["out"] += out; tok["cache_read"] += rd; tok["cache_write"] += w5 + w1
        day = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
        c, basis = u.cost(prices, {"model": model, "input": i, "cache_write_5m": w5, "cache_write_1h": w1,
                                   "cache_read": rd, "output": out, "web_search": 0}, day)
        usd += c
        unpriced = unpriced or basis == "unknown-model"
    return tok, usd, unpriced


def read_sessions(sdir):
    """Live sessions from ~/.claude/sessions/*.json — whitelisted keys only, dead pids skipped."""
    out = []
    for f in sorted(glob.glob(os.path.join(sdir, "*.json"))):
        try:
            j = json.load(open(f))
            pid = int(j.get("pid") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if not isinstance(j, dict) or pid <= 0 or not os.path.isdir("/proc/%d" % pid):
            continue
        out.append({"pid": pid, "sid": str(j.get("sessionId") or ""), "name": str(j.get("name") or ""),
                    "status": str(j.get("status") or ""), "status_at": (j.get("statusUpdatedAt") or 0) / 1000.0,
                    "started": (j.get("startedAt") or 0) / 1000.0, "kind": str(j.get("kind") or "")})
    return out


def read_runs(runs, now_ts):
    """Live dispatched overseers + sid -> run id for recent run streams (first line only)."""
    live, sidmap = [], {}
    try:
        names = os.listdir(runs)
    except OSError:
        return live, sidmap
    for n in names:
        if n.endswith(".jsonl") and now_ts - mtime(os.path.join(runs, n)) < HORIZON_H * 3600:
            try:
                with open(os.path.join(runs, n), "rb") as fh:
                    m = SID_RE.search(fh.read(4096).decode("utf-8", "replace"))
                if m:
                    sidmap[m.group(1)] = re.sub(r"-\d{8}-\d{4,6}$", "", n[:-6])  # coordinate-* streams carry HHMMSS
            except OSError:
                pass
        if n.endswith(".pid"):
            id_ = n[:-4]
            try:
                pid = int(open(os.path.join(runs, n)).read().strip())
                meta = {}
                try:
                    meta = json.load(open(os.path.join(runs, id_ + ".json")))
                except (OSError, ValueError):
                    pass
                if not meta.get("finished") and os.path.isdir("/proc/%d" % pid):
                    live.append({"id": id_, "pid": pid, "started": epoch(meta.get("started") or "") if isinstance(meta.get("started"), str) else 0.0})
            except (OSError, ValueError):
                pass
    return live, sidmap


def bucket(role):
    base = role.split("/")[0]
    if role.endswith("/subagent"):
        return "subagents"
    return {"overseer": "overseers", "job": "jobs", "interactive": "attended", "eval": "eval", "tick": "tick_sweep"}.get(base, base)


def build_agents(repo, now_ts, projects, sessions_dir, cache, runs=None, state=None):
    """-> the `agents` object (see docs/work-board.md §Agents). Pure read; writes only the offset index at `cache`."""
    t0 = time.time()
    u = load_usage(projects, state)
    prices = u.load_prices()
    PROJ = u.PROJECTS
    runs = runs or os.path.join(state or os.path.join(repo, "agents/state"), "runs")
    horizon = now_ts - HORIZON_H * 3600
    mains = [p for p in glob.glob(str(PROJ / "*" / "*.jsonl")) if mtime(p) >= horizon]
    subs = [p for p in glob.glob(str(PROJ / "*" / "*" / "subagents" / "agent-*.jsonl")) if mtime(p) >= horizon]
    idx = Index(cache, u)
    idx.refresh(mains + subs)

    sessions = read_sessions(sessions_dir)
    live_runs, sidmap = read_runs(runs, now_ts)
    by_sid = {os.path.basename(p)[:-6]: p for p in mains}
    midnight = dt.datetime.fromtimestamp(now_ts).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    def role_of(path, sid):
        e = idx.files[path]
        if "role" not in e:
            role, init = u.classify(__import__("pathlib").Path(path))[2:4]
            e["role"], e["init"] = role, init
            idx.dirty = True
        role, init = e["role"], e["init"]
        if role.endswith("/subagent"):
            return role, init
        rid = sidmap.get(sid, "")
        if rid == "tick" or rid.startswith("sweep") or rid.startswith("tick"):
            return "tick", rid
        if rid.startswith("coordinate"):   # headless, cwd = the repo, so the project dir alone reads as attended
            return "coordinator", ""
        if rid.startswith("strategist"):
            return "strategist", rid[len("strategist-"):]
        tm = TITLE_ROLE.match(titles.get(sid, ""))
        if tm and role.startswith("interactive") and tm.group(1).upper() in ("JOB", "SWEEP"):
            return ("job" if tm.group(1).upper() == "JOB" else "tick"), init
        if tm and role.startswith("interactive") and tm.group(1).upper() in ("COORD", "STRAT"):   # the persistent live roles (80-coordinator-live)
            return ("coordinator" if tm.group(1).upper() == "COORD" else "strategist"), init
        return role, init

    titles = {s["sid"]: clean(s["name"], 60) for s in sessions if s["sid"]}

    def title_for(sid, path):
        if sid in titles and titles[sid]:
            return titles[sid]
        rid = sidmap.get(sid)
        if rid:
            return rid
        role, init = role_of(path, sid) if path in idx.files else ("", "")
        return "%s %s" % (role.split("/")[0] or "session", init or sid[:8])

    working, live_sids = [], set()

    def session_row(sid, path, title, kind, state_, idle_s, started, pid):
        e = idx.files.get(path) or {"msgs": {}, "last": [0, "", 0]}
        tok, usd, unpriced = totals(u, prices, e["msgs"])
        role, init = role_of(path, sid) if path in idx.files else ("interactive", "")
        tm = TITLE_ROLE.match(title or "")
        label = {"LORD": "ADJ"}.get(tm.group(1).upper(), tm.group(1).upper()) if tm else {
            "overseer": "OVERSEER", "tick": "TICK", "job": "JOB", "coordinator": "COORDINATOR", "strategist": "STRATEGIST"}.get(role.split("/")[0], "SESSION")
        return {"id": sid[:8], "title": title, "role": label, "initiative": init, "kind": kind,
                "model": short_model(e["last"][1]), "state": state_, "idle_min": int(idle_s // 60) if state_ == "idle" else 0,
                "since": iso(started), "age_min": int((now_ts - started) // 60) if started else 0,
                "tokens": tok, "usd": round(usd, 4), "unpriced": unpriced, "context": e["last"][2], "subagents": []}

    for s in sessions:
        path = by_sid.get(s["sid"])
        if s["sid"]:
            live_sids.add(s["sid"])
        busy = s["status"] == "busy"
        working.append(session_row(s["sid"], path or "", clean(s["name"], 60) or s["sid"][:8], "session",
                                   "busy" if busy else "idle", now_ts - (s["status_at"] or s["started"] or now_ts), s["started"], s["pid"]))
    for r in live_runs:
        cands = [p for p in mains if "-framework-wt-%s/" % r["id"] in p + "/" and (r["started"] == 0 or mtime(p) >= r["started"] - 5)]
        path = max(cands, key=mtime, default=None)
        sid = os.path.basename(path)[:-6] if path else ""
        if sid and sid in live_sids:
            continue
        if sid:
            live_sids.add(sid); titles.setdefault(sid, r["id"])
        age = now_ts - mtime(path) if path else 1e9
        working.append(session_row(sid or r["id"], path or "", r["id"], "overseer", "busy" if age < BUSY_FRESH_S else "idle", age, r["started"], r["pid"]))

    for sid, rid in sidmap.items():   # a headless coordinator / strategist run has no session file and no .pid: its stream is the sign
        path = by_sid.get(sid)
        if not rid.startswith(HEADLESS) or not path or sid in live_sids or now_ts - mtime(path) >= BUSY_FRESH_S:
            continue
        live_sids.add(sid)
        title = "coordinator" if rid.startswith("coordinate") else clean(rid.replace("-", " "), 60)
        titles.setdefault(sid, title)
        working.append(session_row(sid, path, title, "headless", "busy", 0, (idx.files.get(path) or {}).get("first") or mtime(path), 0))

    # ---- subagents (last SUB_HOURS) ----
    sub_rows = []
    for p in subs:
        e = idx.files.get(p)
        if not e:
            continue
        mt = e["mtime"]
        started = e["first"] or mt
        if mt < now_ts - SUB_HOURS * 3600 and started < now_ts - SUB_HOURS * 3600:
            continue
        meta = {}
        try:
            meta = json.load(open(p[:-6] + ".meta.json"))
        except (OSError, ValueError):
            pass
        psid = os.path.basename(os.path.dirname(os.path.dirname(p)))
        parent_path = by_sid.get(psid)
        finished = bool(meta.get("finished")) if isinstance(meta, dict) else False
        running = (not finished) and (now_ts - mt) < RUNNING_FRESH_S and psid in live_sids
        errs = (idx.files.get(parent_path) or {}).get("errs", []) if parent_path else []
        tid = str(meta.get("toolUseId") or "") if isinstance(meta, dict) else ""
        outcome = "running" if running else "error" if tid and tid in errs else "done" if finished else "stopped"
        tok, usd, unpriced = totals(u, prices, e["msgs"])
        sub_rows.append({"parent_id": psid[:8], "parent": title_for(psid, parent_path or ""), "type": clean(meta.get("agentType") or u.classify(__import__("pathlib").Path(p))[4], 40),
                         "label": clean(meta.get("description"), 80), "model": short_model(e["last"][1]), "started": iso(started),
                         "finished": "" if running else iso(mt), "running_min": int((now_ts - started) // 60) if running else 0,
                         "tokens": tok, "usd": round(usd, 4), "unpriced": unpriced, "context": e["last"][2], "outcome": outcome, "_t": started, "_psid": psid})
    sub_rows.sort(key=lambda r: -r["_t"])
    for w in working:
        w["subagents"] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in sub_rows if r["_psid"][:8] == w["id"] and r["outcome"] == "running"]
    subs_out = [{k: v for k, v in r.items() if not k.startswith("_")} for r in sub_rows[:SUB_CAP]]

    # ---- today by role ----
    today = {k: {"tokens": ZERO(), "usd": 0.0, "unpriced": False} for k in ("attended", "overseers", "tick_sweep", "jobs", "subagents")}
    for p, e in idx.files.items():
        parts = p.split("/")
        sid = parts[-3] if "subagents" in parts else os.path.basename(p)[:-6]
        role, _ = role_of(p, sid)
        b = bucket(role)
        tok, usd, unpriced = totals(u, prices, e["msgs"], midnight)
        t = today.setdefault(b, {"tokens": ZERO(), "usd": 0.0, "unpriced": False})
        t["unpriced"] = t["unpriced"] or unpriced
        for k in tok:
            t["tokens"][k] += tok[k]
        t["usd"] += usd
    tot = {"tokens": ZERO(), "usd": 0.0, "unpriced": any(t["unpriced"] for t in today.values())}
    for t in today.values():
        t["usd"] = round(t["usd"], 4)
        for k in t["tokens"]:
            tot["tokens"][k] += t["tokens"][k]
        tot["usd"] += t["usd"]
    tot["usd"] = round(tot["usd"], 4)
    plan = None
    try:
        pd = u.plan_data(dt.datetime.fromtimestamp(now_ts).astimezone())
        if pd.get("latest"):
            L = pd["latest"]
            plan = {"ts": L["ts"], "five_hour_pct": L["five_hour_pct"], "seven_day_pct": L["seven_day_pct"], "pro_equivalent_pct": L["pro_equivalent_pct"]}
    except Exception:
        plan = None
    idx.save()
    working.sort(key=lambda w: (w["state"] != "busy", -w["tokens"]["out"]))
    return {"generated": iso(now_ts), "generated_epoch": int(now_ts), "working": working, "subagents": subs_out,
            "today": {"by_role": today, "total": tot, "plan": plan},
            "scan": {"ms": int((time.time() - t0) * 1000), "files": idx.stats["files"], "files_parsed": idx.stats["parsed"], "bytes_parsed": idx.stats["bytes"]},
            "note": "node1 sessions only (~/.claude on node1); DESKTOP and Claude on other devices are not visible. Titles, labels, models, states, counts and API-equivalent $ only."}
