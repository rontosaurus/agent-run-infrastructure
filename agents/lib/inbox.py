"""inbox — asks addressed to the adjutant or the overmind, and whether anyone has picked them up (spec 80, review 15).

Shared by `agents/bin/board` (the coordinator block of the band / board.json) and `agents/bin/eval` (E-04) so the number agrees.

An *inbox ask* is `agents/state/asks/*.md` whose `kind:` line (within the first 6 lines) contains `for the adjutant` or
`for the overmind` (case-insensitive; `for the overmind/adjutant` matches both). It is *unclaimed* while it has no line starting
`claimed:` or `settled:`. Its age is the days since the date in its filename (`YYYY-MM-DD-…`); no date = age 0.
Stdlib only; never raises into the caller (an unreadable ask contributes nothing).
"""
import datetime as dt, os, re, stat

KIND_RE = re.compile(r"^kind:.*\bfor the (?:adjutant|overmind)\b", re.I)
DONE_RE = re.compile(r"^(?:claimed|settled):", re.M)
DATE_RE = re.compile(r"^(\d{4})-(\d\d)-(\d\d)-")


def parse(name, body):
    """None when this is not an inbox ask, else {"date": date|None, "claimed": bool}."""
    if not any(KIND_RE.search(l) for l in body.split("\n", 6)[:6]):
        return None
    d = None
    m = DATE_RE.match(os.path.basename(name))
    if m:
        try:
            d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return {"date": d, "claimed": bool(DONE_RE.search(body))}


def summarize(items, today):
    """items: parse() results (Nones ignored); today: a date -> (unclaimed count, age in days of the oldest unclaimed, 0 if none)."""
    ages = [max(0, (today - i["date"]).days) if i["date"] else 0 for i in items if i and not i["claimed"]]
    return len(ages), (max(ages) if ages else 0)


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        with os.fdopen(fd, encoding="utf-8", errors="replace") as fh:
            fd = None
            return fh.read(200000)
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)


def scan(asks_dir, today):
    """Read asks_dir (a missing dir or a symlinked dir = nothing) -> (unclaimed, oldest_days)."""
    try:
        if os.path.islink(asks_dir):
            return 0, 0
        names = sorted(n for n in os.listdir(asks_dir) if n.endswith(".md"))
    except OSError:
        return 0, 0
    items = []
    for n in names:
        body = _read(os.path.join(asks_dir, n))
        if body is not None:
            items.append(parse(n, body))
    return summarize(items, today)
