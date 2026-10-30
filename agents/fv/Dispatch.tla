------------------------------ MODULE Dispatch ------------------------------
(***************************************************************************)
(* agents/bin/dispatch + agents/bin/ceiling: unattended dispatchers racing *)
(* on the per-initiative pid file, the worktree and the daily ceiling.     *)
(* One day (the ceiling resets at midnight; within a day it only grows).   *)
(* Costs are in units of one run's --max-budget-usd (Budget).              *)
(* F5/F7 fix (80-fv-protocol-fixes): the check and a `reserved` ledger row *)
(* (= Budget) are one step under a flock on costs.tsv; the run's exit     *)
(* appends a settle row (actual cost) that replaces the reservation, or, *)
(* with no result event, leaves it counted (fail closed).                *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Dispatchers,        \* unattended callers: the live coordinator, the tick, a strategist run …
          Inits,              \* initiative ids
          None,
          Cap,                \* ceiling.json daily_usd, in budget units
          Budget,             \* what one run spends (worst case: its whole --max-budget-usd)
          MaxLaunches,        \* bound on runs in the model
          SerialPerInit,      \* ASSUMPTION A3: two dispatches of the SAME id never overlap (one coordinator, ids chosen by hand)
          CanDieSilently,     \* a run can end with no result event (killed, OOM, reboot) — dispatch:111 records cost null
          \* mutation switches — FALSE in the real-protocol configs
          MUT_NoCeilingCheck, \* drop the ceiling check
          MUT_NoPidCheck,     \* drop the pid check
          MUT_NoReserve,      \* the pre-F5 breaker: check finished spend only (ledger < Cap), reserve nothing
          MUT_NoFailClosed,   \* the pre-F7 settle: no result event → the run counts 0
          MUT_NoClaim         \* the pre-F6 dispatch: no `flock -n runs/<id>.lock` claim

VARIABLES dpc, dI, dRun,      \* dispatcher pc, the id it is dispatching, the run it launched
          pidf,               \* runs/<id>.pid: the run whose pid it holds (0 = no file)
          wt,                 \* worktree $WT_ROOT/<id> exists
          rstate, rinit,      \* per run: "none" | "running" | "done"; its initiative
          nl,                 \* runs launched so far
          ledger,             \* what `ceiling` sums: settled actual costs + open reservations (costs.tsv)
          spent,              \* today's unattended spend in fact (in-flight runs included)
          rspent,             \* per run: what it has spent so far (<= Budget: --max-budget-usd)
          dRes,               \* dispatcher holds an open reservation not yet handed to a run
          claim               \* runs/<id>.lock: the dispatcher holding `flock -n` on it (F6 fix), None = free

vars == <<dpc, dI, dRun, pidf, wt, rstate, rinit, nl, ledger, spent, rspent, dRes, claim>>
Res == IF MUT_NoReserve THEN 0 ELSE Budget
Runs == 1..MaxLaunches

TypeOK ==
  /\ dpc \in [Dispatchers -> {"idle", "claim", "ceil", "pid", "wtcheck", "wtadd", "launch", "pidw"}]
  /\ dI \in [Dispatchers -> Inits \cup {None}]
  /\ dRun \in [Dispatchers -> 0..MaxLaunches]
  /\ pidf \in [Inits -> 0..MaxLaunches]
  /\ wt \in [Inits -> BOOLEAN]
  /\ rstate \in [Runs -> {"none", "running", "done"}]
  /\ rinit \in [Runs -> Inits \cup {None}]
  /\ nl \in 0..MaxLaunches /\ ledger \in Nat /\ spent \in Nat
  /\ rspent \in [Runs -> 0..Budget] /\ dRes \in [Dispatchers -> BOOLEAN] /\ claim \in [Inits -> Dispatchers \cup {None}]

Init ==
  /\ dpc = [d \in Dispatchers |-> "idle"] /\ dI = [d \in Dispatchers |-> None] /\ dRun = [d \in Dispatchers |-> 0]
  /\ pidf = [i \in Inits |-> 0] /\ wt = [i \in Inits |-> FALSE]
  /\ rstate = [r \in Runs |-> "none"] /\ rinit = [r \in Runs |-> None]
  /\ nl = 0 /\ ledger = 0 /\ spent = 0
  /\ rspent = [r \in Runs |-> 0] /\ dRes = [d \in Dispatchers |-> FALSE] /\ claim = [i \in Inits |-> None]

Go(d, to) == dpc' = [dpc EXCEPT ![d] = to] /\ UNCHANGED claim
\* every exit releases the claim (the kernel drops the flock when the process exits; dispatch also `flock -u`s after the pid write)
Quit(d) == /\ dpc' = [dpc EXCEPT ![d] = "idle"] /\ dI' = [dI EXCEPT ![d] = None]
           /\ claim' = [i \in Inits |-> IF claim[i] = d THEN None ELSE claim[i]]
\* exit after the reservation and before the launch: the EXIT trap appends a `released` settle row (dispatch: release())
QuitRelease(d) == /\ Quit(d) /\ dRes' = [dRes EXCEPT ![d] = FALSE]
                  /\ ledger' = IF dRes[d] THEN ledger - Res ELSE ledger
Keep == UNCHANGED <<dRun, pidf, wt, rstate, rinit, nl, ledger, spent, rspent, dRes>>
KeepR == UNCHANGED <<dRun, pidf, wt, rstate, rinit, nl, spent, rspent>>

Begin(d, i) ==          \* `dispatch <id> <brief>` is called
  /\ dpc[d] = "idle" /\ nl < MaxLaunches
  /\ SerialPerInit => \A e \in Dispatchers : dI[e] # i
  /\ Go(d, "claim") /\ dI' = [dI EXCEPT ![d] = i] /\ Keep

Claim(d) ==             \* dispatch:52-54: `exec 9>>runs/<id>.lock; flock -n 9` — busy → exit 1 naming the holder (F6 fix)
  /\ dpc[d] = "claim"
  /\ IF MUT_NoClaim THEN Go(d, "ceil") /\ UNCHANGED dI
     ELSE IF claim[dI[d]] = None
          THEN dpc' = [dpc EXCEPT ![d] = "ceil"] /\ claim' = [claim EXCEPT ![dI[d]] = d] /\ UNCHANGED dI
          ELSE Quit(d)
  /\ Keep

Ceil(d) ==              \* dispatch:69-74: under `flock costs.tsv`, `ceiling --reserve B` (spent + reserved + B <= cap) and the `reserved` row
  /\ dpc[d] = "ceil"
  /\ IF MUT_NoCeilingCheck \/ (IF MUT_NoReserve THEN ledger < Cap ELSE ledger + Budget <= Cap)
     THEN Go(d, "pid") /\ UNCHANGED dI /\ ledger' = ledger + Res /\ dRes' = [dRes EXCEPT ![d] = TRUE]
     ELSE Quit(d) /\ UNCHANGED <<ledger, dRes>>
  /\ KeepR

Pid(d) ==               \* dispatch:89-90: runs/<id>.pid exists and kill -0 succeeds → exit 1
  /\ dpc[d] = "pid"
  /\ LET p == pidf[dI[d]] IN
       IF ~MUT_NoPidCheck /\ p # 0 /\ rstate[p] = "running" THEN QuitRelease(d) ELSE Go(d, "wtcheck") /\ UNCHANGED <<dI, ledger, dRes>>
  /\ KeepR

WtCheck(d) ==           \* dispatch:92: [ ! -d "$wt" ]
  /\ dpc[d] = "wtcheck"
  /\ Go(d, IF wt[dI[d]] THEN "launch" ELSE "wtadd") /\ UNCHANGED dI /\ Keep

WtAdd(d) ==             \* dispatch:93-97: git worktree add — fails on an existing path; set -e exits
  /\ dpc[d] = "wtadd"
  /\ IF wt[dI[d]]
     THEN QuitRelease(d) /\ UNCHANGED wt
     ELSE Go(d, "launch") /\ UNCHANGED <<dI, ledger, dRes>> /\ wt' = [wt EXCEPT ![dI[d]] = TRUE]
  /\ UNCHANGED <<dRun, pidf, rstate, rinit, nl, spent, rspent>>

Launch(d) ==            \* dispatch:102-118: nohup bash -c 'claude -p …' &
  /\ dpc[d] = "launch" /\ nl < MaxLaunches          \* model bound only
  /\ LET r == nl + 1 IN
       /\ rstate' = [rstate EXCEPT ![r] = "running"] /\ rinit' = [rinit EXCEPT ![r] = dI[d]]
       /\ dRun' = [dRun EXCEPT ![d] = r]
  /\ nl' = nl + 1
  /\ dRes' = [dRes EXCEPT ![d] = FALSE]                \* the reservation now belongs to the run (its settle row)
  /\ Go(d, "pidw") /\ UNCHANGED <<dI, pidf, wt, ledger, spent, rspent>>

PidW(d) ==              \* dispatch:121: echo $pid > runs/<id>.pid — AFTER the launch; the claim is released at :124
  /\ dpc[d] = "pidw"
  /\ pidf' = [pidf EXCEPT ![dI[d]] = dRun[d]]
  /\ Quit(d) /\ UNCHANGED <<dRun, wt, rstate, rinit, nl, ledger, spent, rspent, dRes>>

Spend(r) ==             \* a running run spends, up to its --max-budget-usd
  /\ rstate[r] = "running" /\ rspent[r] < Budget
  /\ rspent' = [rspent EXCEPT ![r] = rspent[r] + 1] /\ spent' = spent + 1
  /\ UNCHANGED <<dpc, dI, dRun, pidf, wt, rstate, rinit, nl, ledger, dRes, claim>>

Finish(r) ==            \* the run ends; its exit appends the settle row (ledger_settle): actual cost, or — no result event — nothing
                        \* that releases the reservation (fail closed). MUT_NoFailClosed: the old null → 0.
  /\ rstate[r] = "running"
  /\ rstate' = [rstate EXCEPT ![r] = "done"]
  /\ \E silent \in (IF CanDieSilently THEN BOOLEAN ELSE {FALSE}) :
       ledger' = ledger - Res + (IF silent THEN (IF MUT_NoFailClosed THEN 0 ELSE Res) ELSE rspent[r])
  /\ UNCHANGED <<dpc, dI, dRun, pidf, wt, rinit, nl, spent, rspent, dRes, claim>>

Next ==
  \/ \E d \in Dispatchers : \/ \E i \in Inits : Begin(d, i)
                            \/ Claim(d) \/ Ceil(d) \/ Pid(d) \/ WtCheck(d) \/ WtAdd(d) \/ Launch(d) \/ PidW(d)
  \/ \E r \in Runs : Finish(r) \/ Spend(r)

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
\* S5  At most one live overseer per initiative.
S5 == \A i \in Inits : Cardinality({r \in Runs : rstate[r] = "running" /\ rinit[r] = i}) <= 1

\* S4  unattended spend never exceeds the cap — exact, zero overshoot (F5 fixed: spent + reserved + budget <= cap).
S4 == spent <= Cap

\* S4c the ledger the breaker reads never under-counts the spend (F7 fixed: a silent run keeps its reservation).
S4c == spent <= ledger
=============================================================================
