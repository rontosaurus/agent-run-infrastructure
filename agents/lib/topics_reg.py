"""topics_reg — read the topic register (agents/state/sessions/topics.tsv) for foot, resolve, board and rehydrate (80-topics).

Register rows: colour<TAB>topic<TAB>ids(comma)<TAB>opened<TAB>last<TAB>locked(0|1). Held news: held/<slug>.md, one line each.
Never raises on a missing/odd register: a bad row is skipped, so a reader (board, rehydrate) is never broken by it.
CLI (used by `agents/bin/topics foot|resolve|pick|heading`):  topics_reg.py foot|resolve [words…] | pick <name> [ids…] | heading <name|id> [shape]   (env AGENTS_REPO).

Durable colours (80-topic-colours): agents/state/sessions/topic-colours.tsv, `key<TAB>colour<TAB>name`, key `n:<normalised name>` or `i:<initiative id>`.
initialised from the register on first use, kept when a topic closes, so a topic has the same colour across sessions. `pick` and `heading` write it;
the caller (`agents/bin/topics`) holds the register lock around them. Normalised name: lowercase, dashes/underscores as spaces.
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


CIRCLE = {"🟦": "🔵", "🟥": "🔴", "🟨": "🟡", "🟩": "🟢", "🟪": "🟣", "🟧": "🟠"}
SHAPES = {"update": "", "proposal": "🔺", "ending": "🛑"}


def norm(name):
    return re.sub(r"\s+", " ", re.sub(r"[-_]+", " ", name.lower())).strip()


def map_path(repo):
    return os.path.join(sdir(repo), "topic-colours.tsv")


def read_map(repo):
    """{key: (colour, name)}; bad lines skipped. Never raises."""
    out = {}
    try:
        lines = open(map_path(repo), encoding="utf-8").read().splitlines()
    except OSError:
        return out
    for l in lines:
        p = l.split("\t")
        if len(p) == 3 and p[1] in RING and p[0][:2] in ("n:", "i:"):
            out[p[0]] = (p[1], p[2])
    return out


def write_map(repo, m):
    os.makedirs(sdir(repo), exist_ok=True)
    tmp = map_path(repo) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for k, (c, n) in m.items():
            f.write("%s\t%s\t%s\n" % (k, c, n))
    os.replace(tmp, map_path(repo))


def seed(repo, m):
    """First use: remember every live register topic and its ids. Only when the map file does not exist yet."""
    if os.path.exists(map_path(repo)):
        return m
    for t in read(repo):
        remember(m, t["topic"], t["color"], t["ids"])
    write_map(repo, m)
    return m


def remember(m, name, colour, ids=()):
    m["n:" + norm(name)] = (colour, name)
    for i in ids:
        m["i:" + i] = (colour, name)


def least_used(m, free):
    """The free colour held by the fewest remembered topic names; ring order on a tie."""
    n = {c: 0 for c in RING}
    for k, (c, _) in m.items():
        if k.startswith("n:"):
            n[c] += 1
    return min(free, key=lambda c: (n[c], RING.index(c)))


def recall(m, name, ids=()):
    if "n:" + norm(name) in m:
        return m["n:" + norm(name)][0]
    for i in ids:
        if "i:" + i in m:
            return m["i:" + i][0]
    return ""


def pick(repo, name, ids=()):
    """The colour for `topics open <name> <ids>`: a live topic's own; else the remembered colour if no live topic holds it; else (held, quietly)
    the next free in ring order, the remembered colour staying the preference for next time; a name never seen takes the least-used free colour.
    Two open topics never share: '' when no colour is free (the caller refuses). Names and ids are remembered before returning."""
    m = seed(repo, read_map(repo))
    live = read(repo)
    for t in live:
        if norm(t["topic"]) == norm(name):
            remember(m, t["topic"], t["color"], list(t["ids"]) + list(ids)); write_map(repo, m); return t["color"]
    used = {t["color"] for t in live}
    free = [c for c in RING if c not in used]
    if not free:
        return ""
    old = recall(m, name, ids)
    if old:
        col = old if old in free else free[0]
        remember(m, name, old, ids)      # the remembered colour stays the preference even when a live topic holds it today
    else:
        col = least_used(m, free)
        remember(m, name, col, ids)
    write_map(repo, m)
    return col


def heading(repo, who, shape="update"):
    """`🟢 **Notification hub**` / `🔺🟢 …` / `🛑🟢 …` for a topic named or identified by `who` (case-insensitive name, or an initiative id): an open topic's
    colour, else the remembered one (which a live topic may hold: sharing is allowed here). Writes only the first-use seed; a name in neither raises LookupError."""
    if shape not in SHAPES:
        raise ValueError("shape must be update|proposal|ending")
    m = seed(repo, read_map(repo))
    colour = name = ""
    for t in read(repo):
        if norm(t["topic"]) == norm(who) or who in t["ids"]:
            colour, name = t["color"], t["topic"]; break
    if not colour:
        for k in ("n:" + norm(who), "i:" + who):
            if k in m:
                colour, name = m[k]; break
    if not colour:
        raise LookupError("no open or remembered topic: %s — topics open first" % who)
    return "%s%s **%s**" % (SHAPES[shape], CIRCLE[colour], name.replace("-", " ").replace("_", " "))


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
    elif cmd == "pick" and len(sys.argv) >= 3:
        c = pick(repo, sys.argv[2], sys.argv[3:])
        if c:                      # nothing printed (exit 0) = no free colour; a failure exits non-zero with its own stderr
            print(c)
    elif cmd == "heading" and len(sys.argv) in (3, 4):
        try:
            print(heading(repo, sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else "update"))
        except ValueError as e:
            print("topics: %s" % e, file=sys.stderr); sys.exit(2)
        except LookupError as e:
            print("topics: %s" % e, file=sys.stderr); sys.exit(1)
    else:
        print("usage: topics_reg.py foot|resolve [words…] | pick <name> [ids…] | heading <name|id> [update|proposal|ending]", file=sys.stderr); sys.exit(2)
