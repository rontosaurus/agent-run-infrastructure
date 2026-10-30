------------------------------- MODULE Status -------------------------------
(***************************************************************************)
(* Writers of agents/state/overlord.md.  Locked: `row` (blocking flock via *)
(* status-lock, dirty pre-check + re-check under the lock) and a strategist*)
(* run (non-blocking flock, skips when busy).  Unlocked: the sweep's Edit  *)
(* of *Watching* (sweep.md:38, committed later at :45) and the tick's Edit *)
(* (tick:67-70).  The file is abstracted to the set of edits it contains;  *)
(* each writer contributes one edit.  An Edit-tool or python rewrite is one*)
(* step (read and write are milliseconds apart in one process).            *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS PushCanFail,       \* commit-push can exit non-zero after the commit landed (push/rebase/remotes, commit-push:10)
          CommitCanFail,     \* the commit itself can be refused (H3 pre-commit) — row's own edit is then uncommitted
          MUT_RowNoLock,     \* row edits without taking the status lock
          MUT_RowBlindRestore \* the pre-F8 failure path: any commit-push failure → `git checkout` outside the lock, no HEAD/content check

Writers  == {"row", "strat", "sweep", "tick"}
Locked   == {"row", "strat"}
Free     == "free"

VARIABLES pc, lock, wtree, head, written

vars == <<pc, lock, wtree, head, written>>

TypeOK ==
  /\ pc \in [Writers -> {"start", "lock", "recheck", "edit", "commit", "push", "restore", "commit2", "end"}]
  /\ lock \in Locked \cup {Free}
  /\ wtree \subseteq Writers /\ head \subseteq Writers /\ written \subseteq Writers

Init == /\ pc = [w \in Writers |-> "start"] /\ lock = Free /\ wtree = {} /\ head = {} /\ written = {}

Dirty == wtree # head
Go(w, to) == pc' = [pc EXCEPT ![w] = to]
Edit(w) == /\ wtree' = wtree \cup {w} /\ written' = written \cup {w}

\* ---- row (agents/bin/row) ------------------------------------------------
RowPre ==        \* row:37 — refuse if overlord.md is dirty (outside the lock)
  /\ pc["row"] = "start"
  /\ Go("row", IF Dirty THEN "end" ELSE "lock") /\ UNCHANGED <<lock, wtree, head, written>>
RowLock ==       \* row:79 → status-lock:9 flock -w 60 (blocks; a timeout = exit 99, nothing written)
  /\ pc["row"] = "lock"
  /\ \/ /\ (lock = Free \/ MUT_RowNoLock) /\ Go("row", "recheck")
        /\ lock' = IF MUT_RowNoLock THEN lock ELSE "row"
     \/ /\ lock # Free /\ Go("row", "end") /\ UNCHANGED lock      \* waited 60 s, gave up
  /\ UNCHANGED <<wtree, head, written>>
RowRecheck ==    \* row:81 — dirty under the lock → exit 97
  /\ pc["row"] = "recheck"
  /\ IF Dirty THEN Go("row", "end") /\ lock' = IF lock = "row" THEN Free ELSE lock
              ELSE Go("row", "edit") /\ UNCHANGED lock
  /\ UNCHANGED <<wtree, head, written>>
RowEdit ==       \* row:40-71 python rewrite
  /\ pc["row"] = "edit" /\ Edit("row") /\ Go("row", "commit") /\ UNCHANGED <<lock, head>>
RowCommit ==     \* row:91 commit-push: `git commit -- overlord.md` stages the whole file (others' uncommitted edits ride along).
                 \* The lock is held through commit-push and row's failure branch (F8 fix, row:89-97).
  /\ pc["row"] = "commit"
  /\ \/ /\ head' = wtree /\ Go("row", "push")
     \/ /\ CommitCanFail /\ UNCHANGED head /\ Go("row", "restore")
  /\ UNCHANGED <<lock, wtree, written>>
RowPush ==       \* commit-push's fetch/rebase/push. Ok → exit 0. Fails after the commit → HEAD moved (row:93) → warning, exit 0, no restore.
  /\ pc["row"] = "push"
  /\ \/ Go("row", "end") /\ lock' = IF lock = "row" THEN Free ELSE lock
     \/ /\ PushCanFail
        /\ IF MUT_RowBlindRestore THEN Go("row", "restore") /\ lock' = IF lock = "row" THEN Free ELSE lock
                                ELSE Go("row", "end") /\ lock' = IF lock = "row" THEN Free ELSE lock
  /\ UNCHANGED <<wtree, head, written>>
RowRestore ==    \* row:95-96: the commit was refused (HEAD unmoved): restore only while the file is exactly HEAD + row's edit
                 \* (sha1 compare and checkout, one process inside the lock — modelled atomic like every Edit). Release the lock.
                 \* MUT_RowBlindRestore: the old row:85 — checkout regardless.
  /\ pc["row"] = "restore"
  /\ wtree' = IF MUT_RowBlindRestore \/ wtree = head \cup {"row"} THEN head ELSE wtree
  /\ lock' = IF lock = "row" THEN Free ELSE lock
  /\ Go("row", "end") /\ UNCHANGED <<head, written>>

\* ---- strategist run (agents/bin/strategist:1357-1366) ---------------------
StratTry ==      \* fcntl.flock LOCK_EX|LOCK_NB — busy → "skipped: locked"
  /\ pc["strat"] = "start"
  /\ IF lock = Free THEN lock' = "strat" /\ Go("strat", "edit") ELSE Go("strat", "end") /\ UNCHANGED lock
  /\ UNCHANGED <<wtree, head, written>>
StratEdit == /\ pc["strat"] = "edit" /\ Edit("strat") /\ Go("strat", "commit") /\ UNCHANGED <<lock, head>>
StratCommit ==   \* commits by path inside its run, releases at exit
  /\ pc["strat"] = "commit" /\ head' = wtree /\ lock' = Free /\ Go("strat", "end") /\ UNCHANGED <<wtree, written>>

\* ---- unlocked writers: sweep (Watching lines), tick (Last wake) ----------
UEdit(w) == /\ pc[w] = "start" /\ Edit(w) /\ Go(w, "commit2") /\ UNCHANGED <<lock, head>>
UCommit(w) ==    \* sweep.md:45 / tick:68-70: plain git add + commit, minutes after the edit
  /\ pc[w] = "commit2" /\ head' = wtree /\ Go(w, "end") /\ UNCHANGED <<lock, wtree, written>>

Next ==
  \/ RowPre \/ RowLock \/ RowRecheck \/ RowEdit \/ RowCommit \/ RowPush \/ RowRestore
  \/ StratTry \/ StratEdit \/ StratCommit
  \/ \E w \in {"sweep", "tick"} : UEdit(w) \/ UCommit(w)

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
\* S6  One locked status writer at a time: row's and the strategist's read-modify-write never overlap.
S6 == Cardinality({w \in Locked : pc[w] \in {"recheck", "edit", "commit"}}) <= 1

\* S6b No other writer's edit to overlord.md, once written, is lost (row reverting its OWN failed edit is intended).
S6b == (written \ {"row"}) \subseteq wtree
=============================================================================
