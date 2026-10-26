"""pipelines_romm — the RomM group of the Pipelines block (all RomM-specific reads live here).

Four items, each independent (one failing never blanks the others):
  downloads  qBittorrent, category `manual` ONLY (Mode B hand grabs; the arr categories are never listed)
  library    per platform folder mounted in RomM (read from the LIVE deploy spec): files on disk (node1-side ro mount, cached by
             directory mtime) · rows in RomM's DB · rows matched (any game-metadata id set)
  scan       is a RomM scan running (RQ `scans` queue, read through a tiny stdlib probe run INSIDE the romm container)
  jobs       open `40-romm*` initiatives (status, last activity) and the newest `40-romm*` activity.tsv lines

Fixed commands only (the argv below are constants): one `kubectl exec` per source, no argument is built from data.
Credentials never leave the pods: the DB password is expanded by the shell INSIDE romm-db (MYSQL_PWD, so it is not on a command
line either) and only the SELECT's result rows come back; nothing printed here could contain one.
"""
import json, os, re, stat, time
import pipelines as P

QBT_ARGV = ["kubectl", "-n", "media", "exec", "deploy/acquisition", "-c", "qbittorrent", "--",
            "curl", "-s", "-m", "4", "http://127.0.0.1:8080/api/v2/torrents/info?category=manual"]
ROMM_SPEC_ARGV = ["kubectl", "-n", "games", "get", "deploy", "romm", "-o",
                  'jsonpath={.spec.template.spec.containers[0].volumeMounts}{"\\n"}{.spec.template.spec.volumes}']
# any game-metadata id counts as matched (sgdb = artwork only and hltb = play-time only do not)
MATCH = " OR ".join("r.%s IS NOT NULL" % c for c in
                    ("igdb_id", "moby_id", "ss_id", "ra_id", "launchbox_id", "hasheous_id", "tgdb_id", "flashpoint_id", "gamelist_id", "libretro_id", "steam_id"))
DB_SH = ('MYSQL_PWD="$MARIADB_PASSWORD" mariadb -u"$MARIADB_USER" "$MARIADB_DATABASE" -N -B -e '
         '"SELECT p.id,p.fs_slug,COUNT(r.id),COALESCE(SUM(%s),0),COALESCE(SUM(r.missing_from_fs),0) '
         'FROM platforms p LEFT JOIN roms r ON r.platform_id=p.id GROUP BY p.id,p.fs_slug ORDER BY p.fs_slug"' % MATCH)
DB_ARGV = ["kubectl", "-n", "games", "exec", "deploy/romm-db", "--", "sh", "-c", DB_SH]
PROBE_ARGV = ["kubectl", "-n", "games", "exec", "-i", "deploy/romm", "-c", "romm", "--", "/src/.venv/bin/python", "-"]
PROBE_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "romm_scan_probe.py")

RO_ROOT = "/vol/media/nas3/media/ROMs"     # a hostPath outside this is never listed
MOUNT_RE = re.compile(r"^/romm/library/roms/([A-Za-z0-9_-]{1,40})$")
SPEC_TTL = 600        # the deploy's mounts change on an apply, not by the minute
DB_TTL = 120          # DB counts are re-read this often when no scan is running (every tick while one is)
DISK_TTL = 1800       # directory counts are re-taken when the dir mtime moves, or this old
MAX_ROWS = 20
MAX_NAME = 70


SCANNER = [None]    # set by agents/bin/board: callable(text) -> True when the text is secret-shaped (H3 + token shape)
WITHHELD = "[withheld — H3 pattern]"


def clean(s, n=MAX_NAME):
    s = re.sub(r"[\x00-\x1f\x7f]", " ", str(s))
    s = re.sub(r"\s+", " ", s).strip()
    if SCANNER[0] and SCANNER[0](s):          # scan the FULL string: a cut must never hide half a token from the gate
        return WITHHELD
    return s if len(s) <= n else s[:n - 1] + "…"


# ---------- small JSON cache (0600), outside the www dir ----------
def cache_get(ctx, name, ttl, now):
    try:
        fd = os.open(os.path.join(ctx["cache"], name + ".json"), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and now - float(d.get("at", 0)) < ttl:
            return d.get("v")
    except (OSError, ValueError, TypeError):
        pass
    return None


def cache_put(ctx, name, v, now):
    try:
        os.makedirs(ctx["cache"], mode=0o700, exist_ok=True)
        st = os.lstat(ctx["cache"])
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            return
        os.chmod(ctx["cache"], 0o700)
        p = os.path.join(ctx["cache"], name + ".json")
        try:
            os.unlink(p + ".tmp")
        except OSError:
            pass
        fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"at": now, "v": v}, f)
        os.replace(p + ".tmp", p)
    except OSError:
        pass


# ---------- downloads ----------
def downloads(ctx, now):
    out = ctx["run"](QBT_ARGV)
    try:
        data = json.loads(out)
    except ValueError:
        raise P.SourceError("bad json")
    if not isinstance(data, list):
        raise P.SourceError("bad shape")
    rows, raw = [], []
    for t in data:
        if not isinstance(t, dict) or t.get("category") != "manual":      # belt and braces: the URL already filters
            continue
        pct = float(t.get("progress") or 0) * 100
        speed, eta, state = float(t.get("dlspeed") or 0), t.get("eta"), str(t.get("state") or "?")
        done = pct >= 99.95
        bits = ["%s" % clean(t.get("name") or "?"), "%.1f%%" % pct if pct < 10 else "%d%%" % round(pct)]
        if not done:
            bits.append("%.1f MB/s" % (speed / 1048576))
            if isinstance(eta, (int, float)) and 0 <= eta < 8640000 and speed > 0:
                bits.append("ETA " + P.fmt_dur(eta))
        bits += [P.fmt_bytes(t.get("size")), state, "%s seeds / %s peers" % (int(t.get("num_seeds") or 0), int(t.get("num_leechs") or 0))]
        rows.append(P.row(" · ".join(bits), pct, "ok" if state in ("downloading", "forcedDL", "uploading", "stalledUP", "queuedUP", "forcedUP") else "warn"))
        raw.append({"name": clean(t.get("name") or "?", 200), "size": int(t.get("size") or 0), "progress": round(pct, 2), "dlspeed": int(speed),
                    "eta": eta if isinstance(eta, int) and 0 <= eta < 8640000 else None, "state": state,
                    "seeds": int(t.get("num_seeds") or 0), "peers": int(t.get("num_leechs") or 0)})
    if not rows:
        rows = [P.row("no manual torrents", None, "k")]
    return rows[:MAX_ROWS], {"torrents": raw[:MAX_ROWS]}


# ---------- library ----------
def mounts(ctx, now):
    """fs_slug -> hostPath, from the LIVE deploy spec (the repo file carries a staged guard and is not the truth)."""
    m = cache_get(ctx, "romm-mounts", SPEC_TTL, now)
    if m is not None:
        return m
    out = ctx["run"](ROMM_SPEC_ARGV).split("\n")
    try:
        vms, vols = json.loads(out[0]), json.loads(out[1])
    except (ValueError, IndexError):
        raise P.SourceError("bad spec")
    host = {v.get("name"): (v.get("hostPath") or {}).get("path") for v in vols if isinstance(v, dict)}
    m = {}
    for v in vms:
        mm = MOUNT_RE.match(str(v.get("mountPath", ""))) if isinstance(v, dict) else None
        if mm and host.get(v.get("name")):
            m[mm.group(1)] = host[v["name"]]
    cache_put(ctx, "romm-mounts", m, now)
    return m


def disk_counts(ctx, paths, now):
    """slug -> top-level entries (files and game folders, not dotfiles). Re-counted only when the dir mtime moves."""
    cache = cache_get(ctx, "romm-disk", 10 ** 9, now) or {}
    out, new = {}, {}
    for slug, path in paths.items():
        real = os.path.realpath(path)
        if not (real == ctx["ro_root"] or real.startswith(ctx["ro_root"] + "/")):
            continue
        try:
            mt = os.stat(real).st_mtime
        except OSError:
            continue
        c = cache.get(slug)
        if c and c.get("mtime") == mt and c.get("path") == real and now - c.get("at", 0) < DISK_TTL:
            n, at = c["n"], c["at"]
        else:
            with os.scandir(real) as it:
                n = sum(1 for e in it if not e.name.startswith("."))
            at = now
        out[slug] = n
        new[slug] = {"mtime": mt, "path": real, "n": n, "at": at}
    cache_put(ctx, "romm-disk", new, now)
    return out


def db_rows(ctx, now, scanning):
    c = None if scanning else cache_get(ctx, "romm-db", DB_TTL, now)
    if c is not None:
        return c
    rows = []
    for l in ctx["run"](DB_ARGV).splitlines():
        f = l.split("\t")
        if len(f) != 5:
            raise P.SourceError("bad row")
        try:
            rows.append({"id": int(f[0]), "slug": f[1], "rows": int(f[2]), "matched": int(float(f[3])), "missing": int(float(f[4]))})
        except ValueError:
            raise P.SourceError("bad row")
    cache_put(ctx, "romm-db", rows, now)
    return rows


def library(ctx, now, scanning):
    paths = mounts(ctx, now)
    db = {r["slug"]: r for r in db_rows(ctx, now, scanning)}
    disk = disk_counts(ctx, paths, now)
    rows, raw = [], []
    for slug in sorted(set(paths) | set(db)):
        if slug not in paths:
            continue                                       # in the DB but no longer mounted: not a pipeline
        r, n = db.get(slug), disk.get(slug)
        if r is None:                                      # mounted, no platform row yet: nothing imported
            rows.append(P.row("%s 0/%s files · not imported yet" % (slug, "?" if n is None else n), 0, "k"))
            raw.append({"platform": slug, "disk": n, "rows": 0, "matched": 0, "missing": 0})
            continue
        rows_n, matched = r["rows"], r["matched"]
        pct = (100.0 * matched / rows_n) if rows_n else 0.0
        imp = "%s/%s" % ("?" if rows_n is None else rows_n, "?" if n is None else n)
        text = "%s %s files · matched %s (%d%%)" % (slug, imp, matched, round(pct))
        if r["missing"]:
            text += " · %d missing from fs" % r["missing"]
        behind = n is not None and rows_n is not None and rows_n < n
        rows.append(P.row(text, pct, "warn" if behind or n is None else "ok"))
        raw.append({"platform": slug, "disk": n, "rows": rows_n, "matched": matched, "missing": r["missing"]})
    if not rows:
        rows = [P.row("no platform mounted", None, "k")]
    return rows, {"platforms": raw}


# ---------- scan ----------
def probe(ctx):
    with open(PROBE_SRC, encoding="utf-8") as f:
        src = f.read()
    try:
        d = json.loads(ctx["run"](PROBE_ARGV, stdin=src))
    except ValueError:
        raise P.SourceError("bad json")
    if not isinstance(d, dict) or not isinstance(d.get("running"), list):
        raise P.SourceError("bad shape")
    return d


def scan(d, slugs_by_id):
    running = [j for j in d["running"] if isinstance(j, dict)]
    queued = int(d.get("queued") or 0)
    if not running:
        return [P.row("scan: idle" + (" · %d queued" % queued if queued else ""), None, "k")], {"running": False, "queued": queued}
    rows, raw = [], []
    for j in running[:3]:
        st = j.get("stats") if isinstance(j.get("stats"), dict) else {}
        tot, done = int(st.get("total_roms") or 0), int(st.get("scanned_roms") or 0)
        pt, pd = int(st.get("total_platforms") or 0), int(st.get("scanned_platforms") or 0)
        ids = [i for i in (j.get("platform_ids") or []) if isinstance(i, int)]
        slugs = [s for s in (slugs_by_id.get(i) for i in ids) if isinstance(s, str) and MOUNT_RE.match("/romm/library/roms/" + s)]
        scope = "+".join(s for s in slugs if s) or "all platforms"
        pct = 100.0 * done / tot if tot else None
        text = "scan: %s running · %s · platforms %d/%d · roms %d/%d" % (clean(j.get("task") or "scan", 30).lower().replace(" scan", ""), scope, pd, pt, done, tot)
        if pct is not None:
            text += " (%d%%)" % round(pct)
        if queued:
            text += " · %d queued" % queued
        rows.append(P.row(text, pct, "ok"))
        raw.append({"task": clean(j.get("task") or "scan", 30), "platforms": [s for s in slugs if s], "platforms_done": pd, "platforms_total": pt,
                    "roms_done": done, "roms_total": tot, "queued": queued})
    return rows, {"running": True, "scans": raw}


# ---------- jobs ----------
def jobs(ctx, now):
    j = ctx["jobs"]()
    rows = []
    for i in j.get("initiatives", [])[:8]:
        last = ("last act " + i["last"]) if i.get("last") else "no activity logged"
        rows.append(P.row("%s · %s · %s" % (clean(i["id"], 40), clean(i["status"], 110), last), None, "ok"))
    for a in j.get("activity", [])[:6]:
        rows.append(P.row("%s · %s" % (a["ts"], clean(a["what"], 150)), None, "k"))
    if not rows:
        rows = [P.row("no open 40-romm* initiative, no recent activity", None, "k")]
    return rows, {"initiatives": j.get("initiatives", [])[:8], "activity": j.get("activity", [])[:6]}


# ---------- the group ----------
def read(ctx, now):
    """The qbt exec runs beside the scan probe; the library read waits for the probe (a running scan means fresh DB counts)."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_dl = ex.submit(P.guard, "downloads", "Downloads · qBittorrent (manual)", lambda: downloads(ctx, now))
        try:
            pr, perr = probe(ctx), None
        except Exception as e:  # noqa: BLE001  (class/word only)
            pr, perr = None, (str(e)[:40] if isinstance(e, P.SourceError) else type(e).__name__[:40]) or "failed"
        scanning = bool(pr and pr["running"])
        lib_item = P.guard("library", "Library · RomM", lambda: library(ctx, now, scanning))
        ids = {r["id"]: r["slug"] for r in cache_get(ctx, "romm-db", 10 ** 9, now) or []}     # the library read just refreshed it
        scan_item = P.item("scan", "Scan · RomM", error=perr) if perr else P.guard("scan", "Scan · RomM", lambda: scan(pr, ids))
        job_item = P.guard("jobs", "Jobs in flight · 40-romm*", lambda: jobs(ctx, now))
        return {"id": "romm", "title": "RomM", "items": [f_dl.result(), lib_item, scan_item, job_item]}

