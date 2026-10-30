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


# Function words of 4+ letters: they never make a match on their own (shorter words are ignored by the 4-letter rule anyway).
STOP = frozenset("""about after again also another because been before being cant could didnt does doing done dont each even from going
gonna have here hows into isnt just like lets make many more most much need only other over please same should some still such take
thanks that their them then there these they thing things this those very want wasnt were what whats when where which while will with
would yeah your yours""".split())


def tokens(s):
    """Lowercase alphanumeric runs: `40-restore-check` -> 40, restore, check."""
    return re.findall(r"[a-z0-9]+", s.lower())


def meaningful(tok):
    """A query token that can make a match: at least 4 letters, not a stopword."""
    return len(re.sub(r"[^a-z]", "", tok)) >= 4 and tok not in STOP


def resolve(topics, words):
    """Best topic name for an unnamed turn, `tie: a,b` on a tie, None when nothing in the words belongs to any open topic, '' when none is open.
    A topic matches when a whole id appears in the words (+2 each), or when a meaningful word (4+ letters, no stopword) equals a token of the
    topic's name or of one of its ids (+1 each, distinct words). No match is no match: the most recent topic is not a guess (review 13)."""
    if not topics:
        return ""
    txt = " ".join(words).lower()
    q = {w for w in tokens(txt) if meaningful(w)}
    def score(t):
        s = sum(2 for i in t["ids"] if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(i.lower()), txt))
        have = set(tokens(t["topic"])) | {x for i in t["ids"] for x in tokens(i)}
        return s + len(q & have)
    sc = [(score(t), t) for t in topics]
    best = max(s for s, _ in sc)
    if best <= 0:
        return None
    top = [t["topic"] for s, t in sc if s == best]
    return top[0] if len(top) == 1 else "tie: " + ",".join(top)


if __name__ == "__main__":
    repo = os.environ.get("AGENTS_REPO") or DEFAULT_REPO
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "foot":
        f = foot(repo)
        if f:
            print(f)
    elif cmd == "resolve":
        r = resolve(read(repo), sys.argv[2:])
        if r is None:
            print("no match"); sys.exit(1)
        if not r:
            print("topics: no open topic", file=sys.stderr); sys.exit(1)
        print(r)
    else:
        print("usage: topics_reg.py foot|resolve [words…]", file=sys.stderr); sys.exit(2)
