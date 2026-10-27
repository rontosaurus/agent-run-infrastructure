"""topics_reg — read the topic register (agents/state/sessions/topics.tsv) for foot, resolve, board and rehydrate (80-topics).

Register rows: colour<TAB>topic<TAB>ids(comma)<TAB>opened<TAB>last<TAB>locked(0|1). Held news: held/<slug>.md, one line each.
Never raises on a missing/odd register: a bad row is skipped, so a reader (board, rehydrate) is never broken by it.
CLI (used by `agents/bin/topics foot|resolve`):  topics_reg.py foot|resolve [words…]   (env AGENTS_REPO).
"""
import os, re, sys

RING = ("🟦", "🟥", "🟨", "🟩", "🟪", "🟧")
DEFAULT_REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def sdir(repo):
    return os.path.join(repo, "agents", "state", "sessions")


def slug(s):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]", "-", s.lower())).strip("-")


def read(repo):
    out = []
    try:
        lines = open(os.path.join(sdir(repo), "topics.tsv"), encoding="utf-8").read().splitlines()
    except OSError:
        return out
    for l in lines:
        p = l.split("\t")
        if len(p) != 6 or p[0] not in RING:
            continue
        out.append({"color": p[0], "topic": p[1], "ids": [i for i in p[2].split(",") if i], "opened": p[3], "last": p[4], "locked": p[5] == "1"})
    return sorted(out, key=lambda t: RING.index(t["color"]))


def held(repo, topic):
    try:
        return sum(1 for l in open(os.path.join(sdir(repo), "held", slug(topic) + ".md"), encoding="utf-8") if l.strip())
    except OSError:
        return 0


def foot(repo, topics=None):
    """`🟦 power recovery · 🟥 library (2 held) · 🟨 proton (locked)` — register order; '' when fewer than two topics are live."""
    ts = read(repo) if topics is None else topics
    if len(ts) < 2:
        return ""
    bits = []
    for t in ts:
        n = held(repo, t["topic"])
        tag = " (locked)" if t["locked"] else (" (%d held)" % n if n else "")
        bits.append("%s %s%s" % (t["color"], t["topic"].replace("-", " "), tag))
    return " · ".join(bits)


def square_for(topics, text):
    """Square of the topic whose ids appear in text (whole-token match), else ''."""
    for t in topics:
        for i in t["ids"]:
            if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(i), text):
                return t["color"]
    return ""


def resolve(topics, words):
    """Best topic name for an unnamed turn: topics whose id or name words appear score; ties → `tie: a,b`; no match → most recent."""
    if not topics:
        return ""
    txt = " ".join(words).lower()
    def score(t):
        s = sum(2 for i in t["ids"] if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(i.lower()), txt))
        toks = [w for w in re.split(r"[^a-z0-9]+", t["topic"].lower()) if len(w) > 2]
        return s + sum(1 for w in toks if w in txt)
    sc = [(score(t), t) for t in topics]
    best = max(s for s, _ in sc)
    if best > 0:
        top = [t["topic"] for s, t in sc if s == best]
        return top[0] if len(top) == 1 else "tie: " + ",".join(top)
    return max(enumerate(topics), key=lambda it: (it[1]["last"], it[0]))[1]["topic"]   # same-second ties → the later square


if __name__ == "__main__":
    repo = os.environ.get("AGENTS_REPO") or DEFAULT_REPO
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "foot":
        f = foot(repo)
        if f:
            print(f)
    elif cmd == "resolve":
        r = resolve(read(repo), sys.argv[2:])
        if not r:
            print("topics: no open topic", file=sys.stderr); sys.exit(1)
        print(r)
    else:
        print("usage: topics_reg.py foot|resolve [words…]", file=sys.stderr); sys.exit(2)
