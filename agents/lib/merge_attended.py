#!/usr/bin/env python3
"""merge_attended.py - what a ROLED coordinator's merge may count from the attended verify record committed on main
(overmind review 13, 2026-10-28: the "merge wall" - agents/state/asks/2026-10-28-3-row2-by-hand-reads.md).

The live coordinator's verify cannot run every attestation row (kubectl exec / -o jsonpath / diff are off its allowlist, the write-shape
filter has false positives) and `merge --waive` is denied to it, so a branch whose rows the adjutant verified BY HAND could not merge once
it had to be rebased and re-verified. merge (agents/bin/merge, coordinator only, after the post-rebase re-verify) now asks this module,
for each row that re-verify did not pass, whether the record COMMITTED ON MAIN (`git show main:...`, never the working tree) covers it.
Acceptance is narrow; every condition must hold:
  attended  the fresh row is REFUSED (not FAIL/CHECK/SKIP) and main's record has a row with the SAME Claim whose Result is PASS, and
            - attribution: the row's Actual cell starts `by hand` / `by the adjutant`, or the record has a line `... resolved ... by the
              adjutant ...`, or a header `caller: adjutant|interactive · <ISO ts>` (agents/bin/verify writes it);
            - dated: that evidence's stamp - the row's own `as of <ISO ts>` if it has one, else the marker's/ the title line's timestamp -
              is within the last 24 h (and not in the future).
  waiver    a committed line `waiver: <Claim as in the table> - <reason> - adjutant <ISO ts>` (separator: em dash, en dash, `--` or `-`),
            ts within 24 h, for a fresh row that is REFUSED, FAIL or CHECK (a stale EXPECTATION or an UNVERIFIABLE row - SKIP, an unresolved
            placeholder, is a malformed row and is never waivable). One line covers one row.
  both      the report row (Claim + Verify with + Expected) is unchanged since the commit that last changed the record on main (the attended
            evidence's commit), so the evidence is for these exact commands; with no copy of the report from then, nothing is accepted.
The record's `commit:` binding is merge's own (`bound`), checked before this runs. What this module cannot do: tell who WROTE the committed
text - `by hand` and `waiver:` are claims in a file the coordinator can also write (COORD_WRITE has evals/reports); the bounds are the ones above
plus the drift line merge writes, so the owner sees every use on the board.

CLI (agents/bin/merge):
  accept --stem <report stem> --fresh <record> --fresh-out <verify stdout> --main <main's record> --report-now <report>
         --report-ref <report at the commit that last changed the record on main> [--rewrite <path>]
         stdout: ONE json object {"accepted": [{claim, kind, label, stamp, detail}], "kept": [{status, claim, why}], "drift": "<the one
         waived-verify line merge writes>"} for the non-PASS rows of the fresh run. --rewrite: write the fresh record with the accepted rows
         turned into PASS rows that say where they came from (it is the record that travels with the branch). Exit 3, no stdout, when the
         record and verify's output disagree about the row statuses.
  waivers --main <record>     "<claim key><TAB><n>" for the stored rows a valid waiver line covers (merge's green check counts them PASS)
"""
import datetime, json, re, sys
from importlib.machinery import SourceFileLoader
import importlib.util
from pathlib import Path
sys.dont_write_bytecode = True   # it imports agents/bin/verify to read Attestations tables: no __pycache__ in agents/bin

WINDOW = datetime.timedelta(hours=24)
SKEW = datetime.timedelta(minutes=10)            # a stamp further in the future than this is forged or a clock fault
ATTENDED = ("adjutant", "interactive")           # `caller:` roles whose own verify run counts as attended
WAIVABLE = ("REFUSED", "TIMEOUT", "FAIL", "CHECK")          # fresh statuses a waiver line may cover (SKIP never)
ISO = r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
# The one waiver-line shape (an adjutant's committed `waiver: <claim> - <reason> - adjutant <ISO ts>`). Named module-level so the role guard can
# import or mirror it; group 1 = "<claim> SEP <reason>", group 2 = the stamp. Do not change the text without changing every mirror.
WAIVER_RE = re.compile(r"^\s*(?:[-*>]\s*)?waiver:\s*(.+?)\s+(?:—|–|--|-)\s+adjutant\s+(%s)\s*$" % ISO, re.I)


def parse_ts(s):
    try:
        t = datetime.datetime.fromisoformat((s or "").strip())
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()      # the records' naive stamps are node1-local


def fresh_enough(t, now):
    return t is not None and now - WINDOW <= t <= now + SKEW


def squash(s):
    return re.sub(r"\s+", " ", s or "").strip()


def norm(s):
    """A claim as verify writes it into a record (120 chars, `|` -> `/`), compared case-, space- and markup-insensitively."""
    # verify's roled records write `by·hand` for `by hand` (agents/bin/verify neutralise): the middle dot is a space here, so a neutralised claim still meets its original
    return squash(re.sub(r"[`*]", "", (s or "").replace("\\|", "|").replace("|", "/").replace("\u00b7", " "))).lower()


def cells(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def table(text):
    """The record's table rows: [(claim, result, actual)] in order."""
    out = []
    for l in text.splitlines():
        if not l.startswith("|"):
            continue
        c = cells(l)
        if len(c) < 3 or c[0].lower() == "claim" or set(c[0]) <= set("-: "):
            continue
        out.append((c[0], re.sub(r"[`*]", "", c[1]).strip(), " | ".join(c[2:])))
    return out


def is_pass(result):
    return re.match(r"PASS\b", result, re.I) is not None


def header(text):
    h = re.search(r"^#\s*Verifier record\b.*?[—-]\s*(%s)\s*$" % ISO, text, re.M)
    c = re.search(r"^\s*caller:\s*([A-Za-z0-9_-]+)\s*(?:·|\|)?\s*(%s)?\s*$" % ISO, text, re.M)
    resolved = []
    for l in text.splitlines():
        if l.startswith("|") or re.match(r"\s*waiver:", l, re.I):
            continue
        if re.search(r"\bresolved\b.*\bby the adjutant\b", l, re.I):
            t = re.search(ISO, l)
            resolved.append(parse_ts(t.group(0)) if t else None)
    return {"title_ts": parse_ts(h.group(1)) if h else None,
            "caller": c.group(1).lower() if c else None, "caller_ts": parse_ts(c.group(2)) if c and c.group(2) else None,
            "resolved_ts": resolved}


def attended_stamp(actual, rec, now):
    """(stamp, how) when the row carries attended attribution dated within 24 h; else (None, why)."""
    marks = []
    if re.match(r"\W*by (hand|the adjutant)\b", actual, re.I):
        marks.append(("by hand", rec["title_ts"]))
    if rec["caller"] in ATTENDED:
        marks.append(("caller: " + rec["caller"], rec["caller_ts"]))
    for t in rec["resolved_ts"]:
        marks.append(("resolved by the adjutant", t or rec["title_ts"]))
    if not marks:
        return None, "no attended attribution (the Actual cell must start 'by hand', or the record carry 'resolved ... by the adjutant' or 'caller: adjutant|interactive')"
    m = re.search(r"\bas of\s+(%s)" % ISO, actual, re.I)
    own = parse_ts(m.group(1)) if m else None
    if m and own is None:
        return None, "the row's 'as of' stamp does not parse"
    for how, t in marks:
        t = own or t                                # a row's own stamp is the evidence time; else the marker's / the title line's
        if fresh_enough(t, now):
            return t, how
    return None, "attended evidence is undated, future-dated or older than 24 h"


def waivers(text, now):
    """Valid waiver lines: [{'mid': '<claim> - <reason>', 'ts': datetime, 'used': False}] (adjutant, parseable stamp inside the window)."""
    out = []
    for l in text.splitlines():
        m = WAIVER_RE.match(l)
        t = parse_ts(m.group(2)) if m else None
        if m and fresh_enough(t, now):
            out.append({"mid": squash(m.group(1)), "ts": t, "used": False})
    return out


def waiver_reason(mid, claim_key):
    """The reason when `mid` is '<claim> SEP <reason>' for exactly this claim (a claim may itself contain dashes: try every separator)."""
    for m in re.finditer(r"\s(?:—|–|--|-)\s", mid):
        reason = squash(mid[m.end():])
        if norm(mid[:m.start()]) == claim_key and len(reason) >= 3:
            return reason
    return None


def take_waiver(wv, claim_key):
    for w in wv:
        if not w["used"]:
            r = waiver_reason(w["mid"], claim_key)
            if r:
                w["used"] = True
                return w["ts"], r
    return None


def waived_detail(text, now):
    """{claim key: [(stamp, reason), ...]} - the stored rows (any status but SKIP) a valid waiver line covers; merge's green check treats them as PASS."""
    wv, out = waivers(text, now), {}
    for claim, result, _ in table(text):
        if result.upper().startswith("SKIP"):
            continue
        got = take_waiver(wv, norm(claim))
        if got:
            out.setdefault(norm(claim), []).append(got)
    return out


def waived_counts(text, now):
    return {k: len(v) for k, v in waived_detail(text, now).items()}


def green_drift_text(stem, attended, waived, stored=()):
    """The ONE waived-verify line the green check writes when it rests on rows it did not re-run.
    attended: [claim] (attribution found inside the window); waived: [(claim, stamp, reason)]; stored: [claim] (a stored PASS with no attribution, not re-run)."""
    segs = ["%d attended row(s)" % len(attended)] + (["%d stored PASS row(s) not re-run" % len(stored)] if stored else []) + (["%d waiver(s)" % len(waived)] if waived else [])
    t = "merge's green check accepted " + (", ".join(segs[:-1]) + " and " + segs[-1] if len(segs) > 1 else segs[0]) + " from main's record for %s without a re-run" % stem
    for label, claims in (("attended", attended), ("stored PASS, not re-run", stored)):
        if claims:
            t += "; %s: " % label + "; ".join(cell(c, 80) for c in claims[:5]) + (" ..." if len(claims) > 5 else "")
    if waived:
        t += "; waived: " + "; ".join("%s \u2014 %s \u2014 adjutant %s" % (cell(c, 100), cell(r, 100), st.isoformat(timespec="seconds")) for c, st, r in waived)
    return t


def _report_rows(text):
    path = Path(__file__).resolve().parents[2] / "agents/bin/verify"          # the one parser of an Attestations table
    loader = SourceFileLoader("verify_for_merge", str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("verify_for_merge", loader))
    loader.exec_module(mod)
    out = {}
    for claim, verify, expected in mod.rows(text):
        out.setdefault(norm(claim[:120]), []).append((squash(verify), squash(expected)))
    return out


def decide(fresh, main_text, now, report_now, report_ref):
    """fresh: [(claim, status, actual)] in verify's order -> one dict per non-PASS row:
    {i, status, claim, kind: 'attended'|'waiver'|None, stamp, detail (the evidence / the reason / why it was kept)}."""
    rec, wv, mrows, seen, out = header(main_text), waivers(main_text, now), {}, {}, []
    for claim, result, actual in table(main_text):
        mrows.setdefault(norm(claim), []).append((result, actual))
    try:
        rn = _report_rows(report_now)
        rr = _report_rows(report_ref) if report_ref.strip() else {}
    except Exception as e:                                                    # fail closed: nothing is accepted that cannot be bound
        rn, rr = {}, {}
        print("merge_attended: cannot read the report rows (%s)" % e, file=sys.stderr)
    for i, (claim, status, actual) in enumerate(fresh):
        k = norm(claim[:120])
        n = seen[k] = seen.get(k, -1) + 1                                    # the n-th fresh row of a claim <-> the n-th stored row of it
        if status == "PASS":
            continue
        v = {"i": i, "status": status, "claim": claim, "kind": None, "stamp": None, "detail": ""}
        out.append(v)
        if not rr:
            v["detail"] = "no copy of the report from when the attended evidence reached main"
            continue
        if not rn.get(k) or rn.get(k) != rr.get(k):
            v["detail"] = "the report row (claim, Verify with or Expected) changed since the attended evidence reached main"
            continue
        v["detail"] = "%s: only a REFUSED or TIMEOUT row can stand on main's attended PASS" % status
        if status in ("REFUSED", "TIMEOUT"):
            stored = mrows.get(k, [])
            row = stored[n] if n < len(stored) else None
            if row is None:
                v["detail"] = "main's record has no row with this claim"
            elif not is_pass(row[0]):
                v["detail"] = "main's row is %s, not PASS" % (row[0] or "empty")
            else:
                stamp, how = attended_stamp(row[1], rec, now)
                if stamp is not None:
                    v.update(kind="attended", stamp=stamp, detail=row[1]); continue
                v["detail"] = how
        got = take_waiver(wv, k) if status in WAIVABLE else None
        if got:
            v.update(kind="waiver", stamp=got[0], detail=got[1])
    return out


def cell(s, n=400):
    s = squash(s).replace("|", "/")
    return s if len(s) <= n else s[:n] + "…"


def rewrite(text, verdicts, now):
    """The fresh record with each accepted row turned into a PASS row that says where it came from."""
    by_row = {v["i"]: v for v in verdicts if v["kind"]}
    n_att = sum(1 for v in by_row.values() if v["kind"] == "attended")
    out, idx = [], -1
    for l in text.splitlines():
        if l.startswith("|"):
            c = cells(l)
            if len(c) >= 3 and c[0].lower() != "claim" and not set(c[0]) <= set("-: "):
                idx += 1
                v = by_row.get(idx)
                if v and v["kind"] == "attended":
                    l = "| %s | PASS | accepted from main (attended, %s): %s |" % (c[0], v["stamp"].isoformat(timespec="seconds"), cell(v["detail"]))
                elif v:
                    l = "| %s | PASS | waived by adjutant %s: %s (this run: %s) |" % (c[0], v["stamp"].isoformat(timespec="seconds"), cell(v["detail"], 200), v["status"])
        out.append(l)
        if len(out) == 1:
            out.append("accepted from main: %d attended row(s), %d waiver(s) (merge %s)" % (n_att, len(by_row) - n_att, now.isoformat(timespec="seconds")))
    return "\n".join(out) + "\n"


def drift_text(stem, verdicts):
    acc = [v for v in verdicts if v["kind"]]
    n_att = sum(1 for v in acc if v["kind"] == "attended")
    wv = [v for v in acc if v["kind"] == "waiver"]
    t = "merge accepted %d attended row(s) " % n_att + ("and %d waiver(s) " % len(wv) if wv else "") + "from main for %s" % stem
    if wv:
        t += "; waived: " + "; ".join("%s \u2014 %s \u2014 adjutant %s" % (cell(v["claim"], 100), cell(v["detail"], 100), v["stamp"].isoformat(timespec="seconds")) for v in wv)
    return t


def main(argv):
    if not argv or argv[0] not in ("accept", "waivers"):
        print(__doc__); return 2
    opt, it = {}, iter(argv[1:])
    for a in it:
        if not a.startswith("--"):
            print("merge_attended: unexpected argument %s" % a, file=sys.stderr); return 2
        opt[a[2:]] = next(it, "")
    rd = lambda k: Path(opt[k]).read_text(encoding="utf-8", errors="replace")
    now = datetime.datetime.now().astimezone()
    if argv[0] == "waivers":
        for k, n in sorted(waived_counts(rd("main"), now).items()):
            print("%s\t%d" % (k, n))
        return 0
    fresh_text = rd("fresh")
    fresh = table(fresh_text)
    if [r[1] for r in fresh] != re.findall(r"^(PASS|FAIL|CHECK|REFUSED|TIMEOUT|SKIP)\s", rd("fresh-out"), re.M):
        print("merge_attended: the fresh record and verify's output disagree about the row statuses", file=sys.stderr); return 3
    verdicts = decide(fresh, rd("main"), now, rd("report-now"), rd("report-ref"))
    label = {"attended": "attended", "waiver": "waiver by adjutant"}
    print(json.dumps({
        "accepted": [{"claim": v["claim"], "kind": v["kind"], "label": label[v["kind"]], "stamp": v["stamp"].isoformat(timespec="seconds"),
                      "detail": v["detail"][:300]} for v in verdicts if v["kind"]],
        "kept": [{"status": v["status"], "claim": v["claim"], "why": v["detail"]} for v in verdicts if not v["kind"]],
        "drift": drift_text(opt.get("stem", "?"), verdicts)}))
    if opt.get("rewrite") and any(v["kind"] for v in verdicts):
        Path(opt["rewrite"]).write_text(rewrite(fresh_text, verdicts, now), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
