# Runs INSIDE the romm container (stdin to its python): read-only look at the RQ "scans" queue over a raw redis socket.
# Stdlib only on purpose: importing rq/redis costs ~1.7 s CPU per call, this costs ~30 ms. Only AUTH (if REDIS_PASSWORD is set), SELECT (if REDIS_DB), ZRANGE, HGET and LLEN are sent; reply sizes are capped.
# Job fields are pickles written by RomM itself; Unpickler.find_class returns an inert stub, so nothing is ever imported or called.
import io, json, os, pickle, socket, zlib


def cmd(f, *a):
    f.write(("*%d\r\n" % len(a) + "".join("$%d\r\n%s\r\n" % (len(x.encode()), x) for x in a)).encode()); f.flush()
    return rd(f)


def rd(f):
    l = f.readline().rstrip(b"\r\n"); t, v = l[:1], l[1:]
    if t == b"+": return v.decode()
    if t == b"-": raise RuntimeError(v.decode())
    if t == b":": return int(v)
    if t == b"$":
        n = int(v)
        if n > 1 << 20: raise RuntimeError("reply too large")
        if n < 0: return None
        b = f.read(n + 2); return b[:-2]
    if t == b"*":
        if int(v) > 64: raise RuntimeError("array too large")
        return [rd(f) for _ in range(int(v))]
    raise RuntimeError("bad reply")


class Stub:
    def __init__(self, *a, **k): pass
    def __setstate__(self, s): pass


class U(pickle.Unpickler):
    def find_class(self, m, n): return Stub


def load(b, z=False):
    if b is None: return None
    if z:
        o = zlib.decompressobj(); b = o.decompress(b, 1 << 20)
        if not o.eof: raise RuntimeError("job data too large")
    return U(io.BytesIO(b)).load()


out = {"running": [], "queued": 0}
s = socket.create_connection((os.environ.get("REDIS_HOST") or "127.0.0.1", int(os.environ.get("REDIS_PORT") or 6379)), timeout=3)
f = s.makefile("rwb")
if os.environ.get("REDIS_PASSWORD"): cmd(f, "AUTH", os.environ["REDIS_PASSWORD"])
if os.environ.get("REDIS_DB"): cmd(f, "SELECT", os.environ["REDIS_DB"])
for jid in cmd(f, "ZRANGE", "rq:wip:scans", "0", "-1")[:5]:
    jid = jid.decode().split(":")[0]  # rq 2.x registry members are "<job>:<execution>"
    if not all(c.isalnum() or c == "-" for c in jid): continue
    m = load(cmd(f, "HGET", "rq:job:" + jid, "meta")) or {}
    d = load(cmd(f, "HGET", "rq:job:" + jid, "data"), True)
    kw = d[3] if isinstance(d, tuple) and len(d) > 3 and isinstance(d[3], dict) else {}
    st = m.get("scan_stats") if isinstance(m, dict) else None
    out["running"].append({"task": m.get("task_name") if isinstance(m, dict) else None, "stats": st if isinstance(st, dict) else None,
                           "platform_ids": kw.get("platform_ids"), "scan_type": kw.get("scan_type") if isinstance(kw.get("scan_type"), str) else None})
out["queued"] = cmd(f, "LLEN", "rq:queue:scans")
print(json.dumps(out, default=str))
