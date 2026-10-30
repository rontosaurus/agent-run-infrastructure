------------------------------- MODULE Stars -------------------------------
(***************************************************************************)
(* The star / title / rotation / sweep protocol for ONE role (spec 80).    *)
(* One role suffices: no script or procedure touches two star files in one *)
(* step (the sweep's step 4 treats each star file independently), so roles *)
(* do not interact.  RoleKind picks the code path that differs:            *)
(*   "ADJ"   — ADJ / LORD / MIND: `rotate record` moves the star (2 fields)*)
(*             and close-out deletes the star by field 1.                  *)
(*   "COORD" — COORD / STRAT: `rotate record --role COORD` writes the     *)
(*             closed.tsv row only (F1b fix), so the star does not move; the*)
(*             successor's first turn writes it; close uses `star --clear`.*)
(* Every action is traced to its source line in README.md.                 *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS Sessions,            \* claude.ai session ids the model may use
          None,                \* model value: empty field / no star file
          RoleKind,            \* "ADJ" or "COORD"
          OneProcAtATime,      \* ASSUMPTION A1: no start of this role while a start or rotation of it is in flight
          SweepIsolated,       \* ASSUMPTION A2: the sweep's star read->rm never overlaps a session's start/rotation
          ClearAtomic,         \* COORD/STRAT `star --clear`: check (star:13) and rm (star:14) as one step — ~1 ms apart in one bash process
          \* mutation switches — all FALSE in the real-protocol configs
          MUT_SweepNoWatching,    \* sweep archives role sessions without the Watching line
          MUT_RotateNoStarMove,   \* rotate record does not write the star (ADJ)
          MUT_SuccessorNoCheck,   \* successor's first turn does not confirm/write the star
          MUT_NoDemote,           \* a new start does not demote the old '* ' title
          MUT_SweepDead,          \* the sweep Routine never fires (no fairness for the sweep)
          MUT_NoCAS,              \* the pre-F2 star writes: unconditional `>` (start step 4, successor, rotate record)
          MUT_NoClearIf,          \* the pre-F3/F4 deletes: read, then rm whatever the file holds (ADJ close, sweep)
          MUT_CasIdOnly           \* `--expect` compares field 1 only (no generation)

VARIABLES pc,        \* per-session program counter
          title,     \* "none" | "star" ("* ROLE - ") | "plain" ("ROLE - ") | "check" ("✓ ROLE - ")
          arch,      \* archived on claude.ai
          star,      \* contents of agents/state/sessions/star-<ROLE>: [id, f3] or NoStar (file absent)
          mem,       \* per-session local copy of the star it last read
          succ,      \* successor created by a rotating session
          owes,      \* session holds work not yet recorded in a carry / Watching line
          watching,  \* sessions with a Watching line in overlord.md
          sw,        \* sweep program counter
          swArch,    \* sessions the sweep believes archived (list_sessions snapshot + its own archives)
          swBusy,    \* sessions the sweep saw as working at list time
          swRead,    \* the star the sweep read in step 4
          tries      \* CAS mismatches so far in this start / first turn (one retry, then stop: drop '* ' and report)

vars == <<pc, title, arch, star, mem, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

\* g = field 4, the generation `star` bumps on every write under its flock (F2 fix; absent = 0). `--expect <id>#<g>` compares both:
\* field 1 alone has an ABA (a holder rewriting its own star keeps field 1) — mut-Stars-casidonly shows it.
MaxGen == 12
NoStar == [id |-> None, f3 |-> None, g |-> 0]
Star(s, f) == [id |-> s, f3 |-> f, g |-> IF star.g < MaxGen THEN star.g + 1 ELSE MaxGen]
StarVals == {NoStar} \cup [id : Sessions, f3 : Sessions \cup {None}, g : 0..MaxGen]

StartPcs   == {"st_read", "st_demote", "st_title", "st_star"}
RotPcs     == {"r_record", "r_close"}
SuccPcs    == {}   \* since 80-fv-protocol-fixes the successor's first turn is the start procedure (StartPcs)
ClosePcs   == {"cd_read", "cd_rm"}
WorkingPcs == StartPcs \cup RotPcs \cup SuccPcs \cup ClosePcs
Pcs == {"new", "idle", "closed", "done", "dead"} \cup WorkingPcs

Underway == \E t \in Sessions : pc[t] \in StartPcs \cup RotPcs \cup SuccPcs \cup ClosePcs /\ ~arch[t]
Exists(s) == pc[s] # "new"
Live(s) == pc[s] \notin {"new", "dead", "done", "closed"} /\ ~arch[s]
Acting(s) == ~arch[s]       \* an archived session takes no further steps

TypeOK ==
  /\ pc \in [Sessions -> Pcs]
  /\ title \in [Sessions -> {"none", "star", "plain", "check"}]
  /\ arch \in [Sessions -> BOOLEAN]
  /\ star \in StarVals
  /\ mem \in [Sessions -> StarVals]
  /\ succ \in [Sessions -> Sessions \cup {None}]
  /\ owes \in [Sessions -> BOOLEAN]
  /\ watching \subseteq Sessions
  /\ sw \in {"idle", "arch", "read", "rm"}
  /\ swArch \subseteq Sessions /\ swBusy \subseteq Sessions
  /\ swRead \in StarVals
  /\ tries \in [Sessions -> 0..1]

Init ==
  /\ pc = [s \in Sessions |-> "new"]
  /\ title = [s \in Sessions |-> "none"]
  /\ arch = [s \in Sessions |-> FALSE]
  /\ star = NoStar
  /\ mem = [s \in Sessions |-> NoStar]
  /\ succ = [s \in Sessions |-> None]
  /\ owes = [s \in Sessions |-> FALSE]
  /\ watching = {}
  /\ sw = "idle" /\ swArch = {} /\ swBusy = {} /\ swRead = NoStar
  /\ tries = [s \in Sessions |-> 0]

SweepQuiet == SweepIsolated => sw \notin {"read", "rm"}
ProcGate == (OneProcAtATime => ~Underway) /\ SweepQuiet

----------------------------------------------------------------------------
(* Session start — prompts/session-title.md "On start" steps 1-4.          *)
Open(s) ==
  /\ pc[s] = "new" /\ ProcGate
  /\ pc' = [pc EXCEPT ![s] = "st_read"]
  /\ UNCHANGED <<title, arch, star, mem, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

StRead(s) ==            \* step 2: read star-<ROLE>
  /\ pc[s] = "st_read" /\ Acting(s)
  /\ mem' = [mem EXCEPT ![s] = star]
  /\ pc' = [pc EXCEPT ![s] = "st_demote"]
  /\ UNCHANGED <<title, arch, star, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

StDemote(s) ==          \* step 2: retitle the named session to its stored title minus '* ' (fails = ignored if archived)
  /\ pc[s] = "st_demote" /\ Acting(s)
  /\ LET o == mem[s].id IN
       title' = IF o # None /\ o # s /\ ~arch[o] /\ ~MUT_NoDemote
                THEN [title EXCEPT ![o] = "plain"] ELSE title
  /\ pc' = [pc EXCEPT ![s] = "st_title"]
  /\ UNCHANGED <<mem, arch, star, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

StTitle(s) ==           \* step 3: set_session_title '* <ROLE> - <what>'
  /\ pc[s] = "st_title" /\ Acting(s)
  /\ title' = [title EXCEPT ![s] = "star"]
  /\ pc' = [pc EXCEPT ![s] = "st_star"]
  /\ UNCHANGED <<arch, star, mem, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

\* CAS (F2 fix): `agents/bin/star <ROLE> <id> <title> --expect <field 1 read>` writes under flock only if field 1 is still that;
\* else exit 3. The prompt: one retry (back to step 2), then stop — drop the '* ' and report (session-title.md step 4).
CasWrite(s) ==
  IF MUT_NoCAS \/ (star.id = mem[s].id /\ (MUT_CasIdOnly \/ star.g = mem[s].g))
  THEN /\ star' = Star(s, s) /\ pc' = [pc EXCEPT ![s] = "idle"] /\ mem' = [mem EXCEPT ![s] = NoStar]
       /\ tries' = [tries EXCEPT ![s] = 0] /\ UNCHANGED title
  ELSE IF tries[s] = 0
       THEN /\ tries' = [tries EXCEPT ![s] = 1] /\ pc' = [pc EXCEPT ![s] = "st_read"] /\ UNCHANGED <<star, mem, title>>
       ELSE /\ title' = [title EXCEPT ![s] = "plain"] /\ pc' = [pc EXCEPT ![s] = "idle"]
            /\ tries' = [tries EXCEPT ![s] = 0] /\ mem' = [mem EXCEPT ![s] = NoStar] /\ UNCHANGED star

StStar(s) ==            \* step 4: agents/bin/star --expect (CAS)
  /\ pc[s] = "st_star" /\ Acting(s)
  /\ CasWrite(s)
  /\ UNCHANGED <<arch, succ, owes, watching, sw, swArch, swBusy, swRead>>

Work(s) ==              \* the session picks up work nobody else has recorded yet
  /\ pc[s] = "idle" /\ Acting(s) /\ ~owes[s]
  /\ owes' = [owes EXCEPT ![s] = TRUE]
  /\ UNCHANGED <<pc, title, arch, star, mem, succ, watching, sw, swArch, swBusy, swRead, tries>>

----------------------------------------------------------------------------
(* Rotation — prompts/rotation.md steps 1-6.  Steps 1-3 (carry, books,    *)
(* commit) record the session's work: owes := FALSE at RotCreate.          *)
RotCreate(s) ==         \* step 4: create_session the successor, titled '* <ROLE> - <what> (cont.)'
  /\ pc[s] = "idle" /\ Acting(s) /\ title[s] = "star" /\ ProcGate
  /\ \E n \in Sessions :
       /\ pc[n] = "new"
       \* the successor's first turn runs On start steps 2-4 (rotation.md, F1/F2 fix): read, demote another holder, CAS-write the star
       /\ pc' = [pc EXCEPT ![s] = "r_record", ![n] = IF MUT_SuccessorNoCheck THEN "idle" ELSE "st_read"]
       /\ title' = [title EXCEPT ![n] = "star"]
       /\ succ' = [succ EXCEPT ![s] = n]
  /\ owes' = [owes EXCEPT ![s] = FALSE]
  /\ UNCHANGED <<arch, star, mem, watching, sw, swArch, swBusy, swRead, tries>>

RotRecord(s) ==         \* step 5: rotate record — writes star = <new>\t<title> (NO field 3) only if field 1 is still <old> (F2 CAS, under
                        \* the star flock); COORD/STRAT: the row only, no star write
  /\ pc[s] = "r_record" /\ Acting(s)
  /\ star' = IF RoleKind = "ADJ" /\ ~MUT_RotateNoStarMove /\ (MUT_NoCAS \/ star.id = s) THEN Star(succ[s], None) ELSE star
  /\ pc' = [pc EXCEPT ![s] = "r_close"]
  /\ UNCHANGED <<title, arch, mem, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

RotClose(s) ==          \* step 6: set_session_title '✓ …' then archive_session on self
  /\ pc[s] = "r_close" /\ Acting(s)
  /\ title' = [title EXCEPT ![s] = "check"]
  /\ arch' = [arch EXCEPT ![s] = TRUE]
  /\ pc' = [pc EXCEPT ![s] = "done"]
  /\ UNCHANGED <<star, mem, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

----------------------------------------------------------------------------
(* Close — session-title.md "On close" steps 1-2 (rotation.md "Close      *)
(* without continuing" points there): retitle ✓, then ADJ/MIND read the   *)
(* star and delete the file if field 1 names this session (a Read, then an *)
(* rm: two tool calls); COORD/STRAT run `star --clear` (field 3 check + rm *)
(* in one process, star:13-14).                                            *)
CloseDone(s) ==
  /\ pc[s] = "idle" /\ Acting(s) /\ ProcGate
  /\ owes' = [owes EXCEPT ![s] = FALSE]
  /\ title' = [title EXCEPT ![s] = "check"]
  /\ pc' = [pc EXCEPT ![s] = "cd_read"]
  /\ UNCHANGED <<arch, star, mem, succ, watching, sw, swArch, swBusy, swRead, tries>>

CdRead(s) ==            \* ADJ: read star-<ROLE>; COORD: star --clear (check+rm as one step when ClearAtomic)
  /\ pc[s] = "cd_read" /\ Acting(s)
  /\ IF RoleKind = "COORD" /\ ClearAtomic
     THEN /\ star' = IF star.id # None /\ star.f3 = s THEN NoStar ELSE star
          /\ pc' = [pc EXCEPT ![s] = "closed"]
          /\ UNCHANGED mem
     ELSE IF RoleKind = "ADJ" /\ ~MUT_NoClearIf        \* F4 fix: `star --clear-if <ROLE> <this id>` — check + rm under the star flock
     THEN /\ star' = IF star.id = s THEN NoStar ELSE star
          /\ pc' = [pc EXCEPT ![s] = "closed"]
          /\ UNCHANGED mem
     ELSE /\ mem' = [mem EXCEPT ![s] = star]
          /\ pc' = [pc EXCEPT ![s] = "cd_rm"]
          /\ UNCHANGED star
  /\ UNCHANGED <<title, arch, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

CdRm(s) ==              \* delete the FILE if what was read named this session (ADJ: field 1; COORD: field 3) — not re-read at rm time
  /\ pc[s] = "cd_rm" /\ Acting(s)
  /\ star' = IF mem[s].id # None /\ (IF RoleKind = "ADJ" THEN mem[s].id = s ELSE mem[s].f3 = s) THEN NoStar ELSE star
  /\ mem' = [mem EXCEPT ![s] = NoStar]
  /\ pc' = [pc EXCEPT ![s] = "closed"]
  /\ UNCHANGED <<title, arch, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

Crash(s) ==             \* the process dies; no close step runs
  /\ pc[s] \in WorkingPcs \cup {"idle"} /\ Acting(s)
  /\ pc' = [pc EXCEPT ![s] = "dead"]
  /\ mem' = [mem EXCEPT ![s] = NoStar]
  /\ UNCHANGED <<title, arch, star, succ, owes, watching, sw, swArch, swBusy, swRead, tries>>

----------------------------------------------------------------------------
(* The daily sweep — prompts/sweep.md steps 3-4.                            *)
SwList ==               \* step 3: list_sessions once — a snapshot
  /\ sw = "idle"
  /\ sw' = "arch"
  /\ swArch' = {s \in Sessions : arch[s]}
  /\ swBusy' = {s \in Sessions : pc[s] \in WorkingPcs \cup {"new"}}   \* working, or not yet existing (so not idle > 12 h)
  /\ UNCHANGED <<pc, title, arch, star, mem, succ, owes, watching, swRead, tries>>

SwArchive(s) ==         \* step 3 table: archive by title + idle age (age abstracted: any non-working session may be old enough)
  /\ sw = "arch" /\ Exists(s) /\ ~arch[s] /\ s \notin swBusy
  /\ arch' = [arch EXCEPT ![s] = TRUE]
  /\ watching' = IF title[s] \in {"star", "plain"} /\ ~MUT_SweepNoWatching
                 THEN watching \cup {s} ELSE watching      \* role title, not ✓: Watching line first
  /\ swArch' = swArch \cup {s}
  /\ UNCHANGED <<pc, title, star, mem, succ, owes, sw, swBusy, swRead, tries>>

SwToRead ==
  /\ sw = "arch" /\ (SweepIsolated => ~Underway)
  /\ sw' = "read"
  /\ UNCHANGED <<pc, title, arch, star, mem, succ, owes, watching, swArch, swBusy, swRead, tries>>

SwRead ==               \* step 4: read star-<ROLE>
  /\ sw = "read"
  /\ swRead' = star /\ sw' = "rm"
  /\ UNCHANGED <<pc, title, arch, star, mem, succ, owes, watching, swArch, swBusy, tries>>

SwRm ==                 \* step 4: if that id was archived, `star --clear-if <ROLE> <that id>` (F3 fix: deletes only if field 1 is still it)
  /\ sw = "rm"
  /\ star' = IF swRead.id # None /\ swRead.id \in swArch /\ (MUT_NoClearIf \/ star.id = swRead.id) THEN NoStar ELSE star
  /\ sw' = "idle" /\ swRead' = NoStar
  /\ UNCHANGED <<pc, title, arch, mem, succ, owes, watching, swArch, swBusy, tries>>

----------------------------------------------------------------------------
SessionStep(s) ==
  \/ StRead(s) \/ StDemote(s) \/ StTitle(s) \/ StStar(s)
  \/ RotRecord(s) \/ RotClose(s)
  \/ CdRead(s) \/ CdRm(s)

Next ==
  \/ \E s \in Sessions :
       Open(s) \/ SessionStep(s) \/ Work(s) \/ RotCreate(s) \/ CloseDone(s) \/ Crash(s) \/ SwArchive(s)
  \/ SwList \/ SwToRead \/ SwRead \/ SwRm

\* Fairness for L1 only: a session that has not crashed finishes the step it is on;
\* the sweep keeps running (it is a Routine — it has died before, 10-18: this is an assumption).
Fairness ==
  /\ \A s \in Sessions : WF_vars(SessionStep(s))
  /\ MUT_SweepDead \/ ( /\ \A s \in Sessions : SF_vars(SwArchive(s))
                        /\ WF_vars(SwList) /\ WF_vars(SwToRead) /\ WF_vars(SwRead) /\ WF_vars(SwRm) )

Symm == Permutations(Sessions)

Spec == Init /\ [][Next]_vars
FairSpec == Spec /\ Fairness

----------------------------------------------------------------------------
(* Properties.  Quiescent = no session mid-procedure and the sweep idle:   *)
(* the transient two-'*' window inside a rotation (successor titled before *)
(* the predecessor retitles ✓) is by design and excluded.                  *)
Quiescent == (\A s \in Sessions : pc[s] \notin WorkingPcs) /\ sw = "idle"
StarHolders == {s \in Sessions : Live(s) /\ title[s] = "star"}

\* S1  At most one live '* <ROLE>' session.
S1 == Quiescent => Cardinality(StarHolders) <= 1

\* S2  If a live session holds the '* ' title, the star file names a live '* ' holder (never zero, never someone else).
S2 == (Quiescent /\ StarHolders # {}) => (star.id \in StarHolders)

\* S2f The star names its holder with field 3 (session-title.md step 4: "a star without it reads as not live").
S2f == (Quiescent /\ star.id # None /\ Live(star.id)) => star.f3 = star.id

\* S3  The sweep never archives a session holding unrecorded work without a Watching line.
S3 == \A s \in Sessions : (arch[s] /\ owes[s]) => s \in watching

\* L1  A stale star (names a session that is no longer live) is eventually cleared or superseded.
Stale == star.id # None /\ ~Live(star.id)
L1 == Stale ~> ~Stale
=============================================================================
