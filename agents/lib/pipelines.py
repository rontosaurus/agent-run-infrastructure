"""pipelines — "what is in flight and how far along", for the board (initiative 80-board-band round 3).

Builds the object that `agents/bin/board --pipelines-only` writes to pipelines.json every 30 s and that the band and the
full board draw. A PROJECTION: every source is read-only, every command is a fixed argv (no shell on the host, no user or
model text ever interpolated into one), nothing is triggered.

Shape (display-ready: the clients only draw `text` and a CSS bar from `pct`, with textContent):
  {generated, generated_epoch, groups:[{id, title, items:[{kind, title, status:"ok"|"unavailable", error, rows:[{text, pct, tone}], raw}]}]}
A source that fails becomes its own item with status "unavailable" and a fixed error word (exception CLASS only, never
stderr or output — those can carry anything); the other items of the group still render.

Other pipelines are added by appending a reader to GROUPS: `reader(ctx) -> {id, title, items}`. The RomM-specific reads live in
pipelines_romm.py and nowhere else.
"""
import json, os, subprocess, time
from concurrent.futures import ThreadPoolExecutor

EXEC_TIMEOUT = 8   # seconds, per kubectl exec


class SourceError(Exception):
    """A source failed; str(e) is a fixed short word safe to publish."""


def run_argv(argv, stdin=None, timeout=EXEC_TIMEOUT):
    """The one place a process starts. No shell. Returns stdout text; any failure -> SourceError with a fixed word."""
    try:
        r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise SourceError("timeout")
    except OSError:
        raise SourceError("cannot run")
    if r.returncode != 0:
        raise SourceError("exit %d" % r.returncode)
    return r.stdout


def item(kind, title, rows=None, raw=None, error=None):
    return {"kind": kind, "title": title, "status": "unavailable" if error else "ok", "error": error or "",
            "rows": rows or [], "raw": raw if raw is not None else {}}


def guard(kind, title, fn):
    """Run one source reader; a failure is its own 'unavailable' item, never an exception."""
    try:
        rows, raw = fn()
        return item(kind, title, rows, raw)
    except SourceError as e:
        return item(kind, title, error=str(e)[:40] or "failed")
    except Exception as e:  # noqa: BLE001  (class name only — the message may carry anything)
        return item(kind, title, error=type(e).__name__[:40])


def fmt_dur(s):
    s = int(s)
    if s < 90:
        return "%ds" % s
    m = s // 60
    if m < 90:
        return "%dm" % m
    h = m // 60
    return "%dh" % h if h < 48 else "%dd" % (h // 24)


def fmt_bytes(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return ("%.0f %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024


def row(text, pct=None, tone="ok"):
    return {"text": text, "pct": None if pct is None else round(max(0.0, min(100.0, float(pct))), 1), "tone": tone}


def build_pipelines(now_epoch, ctx, readers=None, keep_raw=False):
    """ctx: dict with `run` (argv runner), `cache` (dir), `jobs` (callable -> {initiatives, activity}), `ro_root`.
    The readers fan their kubectl execs out on threads, so a tick costs roughly the slowest exec, not the sum."""
    import pipelines_romm
    readers = readers if readers is not None else [pipelines_romm.read]
    groups = []
    with ThreadPoolExecutor(max_workers=4) as ex:      # groups are independent; each reader fans out its own execs
        futs = [ex.submit(r, ctx, now_epoch) for r in readers]
        for f in futs:
            try:
                groups.append(f.result(timeout=60))
            except Exception as e:  # noqa: BLE001
                groups.append({"id": "?", "title": "pipeline", "items": [item("group", "pipeline", error=type(e).__name__[:40])]})
    if not keep_raw:      # `raw` is for tests and other readers of the Python object; neither client draws it, so it is never published
        for g in groups:
            for it in g.get("items", []):
                it.pop("raw", None)
    return {"generated_epoch": int(now_epoch), "generated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now_epoch)), "groups": groups}
