# Agent framework — routing, gates, action classes (operational tables)

*The one page every role reads. Rationale and history live in
[`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md). If this file and
the spec disagree, this file is what runs and the spec gets corrected.*

## 1. Roles and models

| Role | Runs as | Model | Tools | Writes |
|---|---|---|---|---|
| **overmind** | interactive session **with the owner**, `/overmind` | the model the owner's session runs — Fable or Opus (Q1, 2026-09-30; reviews 4–5 ran on Opus) | all | `agents/**`, spec 80 |
| **overlord** | interactive session, `/overlord` (later: heartbeat timer) | Opus | read-only + **verification commands** + `agents/bin/*` | `agents/state/overlord.md`, notes, drift, merges |
| **overseer** | headless `claude -p` via `agents/bin/dispatch`, one per initiative | Sonnet (Opus when the brief says `design`) | all, on branch `init/<id>` | the spec it executes, its report |
| **worker** | subagent of an overseer, or of the attended overlord to execute a change (2026-10-01) | Sonnet | all except Agent | working tree; an A1s only on a specialist's `SIGN:`, an A2 only on a quoted go (§3) |
| **scout** | subagent | Haiku | read-only | nothing |
| **verifier** | subagent (overlord or overseer) | Haiku | read-only Bash | nothing |
| **security** | subagent, specialist | Opus | read-only | nothing (returns a review) |
| **on-call** | subagent, specialist | Sonnet | read-only + diagnostics | nothing (returns a diagnosis) |
| **household-impact** | subagent, specialist | Sonnet | read-only | nothing (returns a review) |
| **optimization** | subagent, specialist | Sonnet | read-only | nothing (returns a review) |
| **design-review** | subagent, the F-gate reviewer | Fable | read-only | nothing (returns a verdict) |
| **job** | its own claude.ai session, started by the overlord with `create_session` (added 2026-09-30); standalone one-offs only, initiative always `-` (2026-10-01) | Sonnet (Opus if the brief says judgement) | all; A2 staged, never run without the owner's go in that session | its result file `state/jobs/`, its *Watching* line |
| **sweep** | one persistent session `SWEEP - daily`, woken by a Routine at 04:52 America/Chicago (added 2026-09-30) | Sonnet (Haiku until 2026-10-05: a Haiku session prompted on every command in auto mode) | session tools + Edit | archives sessions; *Watching* lines; `state/sweep.log` |
| **researcher** | subagent, specialist (added 2026-09-30) | Sonnet | read-only + WebSearch/WebFetch | nothing (returns a fact table: claim · URL · verbatim quote · status) |

Rules of thumb: **reading is Haiku, doing is Sonnet, judging is Opus, designing is Fable.**
**Computing over data is doing, not reading** — totals, shares, per-hour aggregates, "latest version",
windows-from-usage go to a `worker` (Sonnet); a scout may fetch the rows for it *(review 4, 2026-09-30:
golden `scout-hour-aggregation` — Haiku scout missed before AND after a persona edit, Sonnet scout and
Sonnet worker both caught)*.
A role never calls a model above its row without logging a drift line (`agents/bin/drift`).

## 2. Gates — three classes

**Class H — hook-enforced, mechanical, everywhere.** Enforced by `agents/hooks/*` on every session
on node1, interactive or headless. A model never gets to argue with these.

| # | Rule | Where |
|---|---|---|
| H1 | No `notify.notify`, no `mobile_app_second_phone`, in any command (the no-sends rule) | `guard-bash.sh` |
| H2 | No bare `bws secret list` (must be projected through `jq` to key,id); never `bws` under a project other than `node1` | `guard-bash.sh` |
| H3 | No secret-shaped string in a commit (patterns in the hook); warn when code/manifests change without a spec or doc | `hooks/git/pre-commit` |
| H4 | A2-class command shapes (list below): **blocked** in unattended runs (`AGENT_ROLE` set) — stage it; **asked** in attended sessions and their subagents — the hook returns a permission prompt and the owner's answer on it is the go for exactly that command *(review 8, 2026-10-05; live once `guard-bash.sh.next` is installed by the owner's hand, `briefs/80-hook-h4-ask.md` — until then attended H4 is silent)*. Branch discipline (push, main) and phone pushes bind unattended runs only | `guard-bash.sh` |
| H7 | Send-capable connector tools (Mail send/reply/forward, Calendar event writes and RSVPs, Todoist comments/assignments) and the gate files (`~/.claude/settings.json`, `agents/hooks/**` in the main clone) are behind permission **deny** rules — a deny holds in every permission mode, bypass included (verified 2026-10-05), and a bare deny removes the tool from the model's context *(review 8; the owner's hand, `briefs/80-settings-deny-sends.md`)* | `~/.claude/settings.json` → `permissions.deny` |
| H5 | Every session registers itself; a session start prints the other live sessions (the 08-11 lesson) | `session-start.sh` |
| H6 | Attended sessions get a context-size notice (never a block): once at ~150k tokens and every +100k after, and on a resume after ≥55 min idle with ≥60k context (full cache re-write). Thresholds in `context-watch.conf`. The owner 2026-09-30, for the Pro usage target | `context-watch.sh` (UserPromptSubmit) |

**Class S — specialist judgment, required before merge.** The overseer must obtain the review and
attach its verdict to the report. Sonnet/Opus-priced; minutes, not hours.

| Trigger (the change touches…) | Specialist |
|---|---|
| ingress, Traefik, tunnel-agent, Pocket ID, TLS, network policy, UniFi/firewall, anything that reads or moves a token | **security** |
| Jellyfin/Plex/arr, Home Assistant, room1, Photos-app, the GPU, DNS/AdGuard, anything that runs during 18:00–23:00 | **household-impact** |
| a new or rewritten manifest, CronJob, timer, or script | **optimization** |
| any incident, alert, or "X is down" | **on-call** first, before anyone restarts anything |

**Class F — Fable design review, highly recommended.** The overseer stops and the overlord dispatches
`design-review` (or holds for the owner). Skipping one is allowed **only** with a drift line naming who
waived it and why.

| Trigger |
|---|
| Proposing a decision-log amendment (only the owner amends; Fable drafts the proposal) |
| Creating a spec or revising one beyond its Status line and Log |
| Designing a new service or automation (rule 7 tier assignment happens here) |
| Anything touching identity (people.example), the vault, secrets architecture, storage layout, or **designing** a backup mechanism, destination or retention *(not adding a consumer stanza to an already-reviewed collector — that is class S; clarified 2026-09-25 after the 09-24 waiver)* |
| Anything that would send to a person |
| Changing a persona, a model row, a gate (hook or trigger), a budget, or a *rule* in a prompt (`agents/personas/`, `ROUTING.md`, `hooks/`, the rules in `prompts/*`, this spec's design) — overmind territory, with the owner. *Narrowed 2026-10-05, review 7: tooling under `agents/bin/`, prompt wording and state-file fixes land through a normal initiative or an attended overlord fix when the report (or commit) flags `framework`, and the next review logs them — the old "any change to `agents/**`" was crossed four times in five days with no waiver line* |

## 3. Action classes

| Class | Meaning | Who may, when |
|---|---|---|
| **A0** read-only | inspect, list, get, diff, dry-run | anyone, anytime |
| **A1** reversible and logged | `rollout restart`, scale (not to zero), `kubectl delete pod` of a **named** controller-owned pod (it comes back), `kubectl apply` of a **reviewed** manifest, edits on a git branch, moves within staging dirs (`_TO_DELETE`), HA `persistent_notification.create` | overseer/worker unattended, **every one recorded in the report** |
| **A1s** stops a running thing — recoverable, its progress is lost *(added 2026-10-02, the owner)* | `kubectl delete job` of a **named** Job, scale to zero, force-delete of a pod, suspending a CronJob mid-run. Never by label selector, `--all` or a glob; never in `id`, `cert-manager`, `kube-system` or on `network/tunnel-agent` — those are A2 | **on a specialist's sign-off, not the owner's go.** A reviewer **other than the proposer** — `on-call`, or `household-impact` when on-call proposed it — ends its verdict with `SIGN: <exact command>`; the overlord (or overseer) briefs a `worker` with `SIGNED by <persona> (proposer: <who>): "<verdict verbatim>"` + `RUN:`; the worker looks at the target first and stops if it is not what the sign-off describes. The owner is **told after** (the next message to him and the report), never asked |
| **A2** irreversible | delete (files, PVCs, namespaces, DNS records), decision-log edits, sends to any person, storage/array layout, secret rotation, purchases, `git push --force`, host reboot/shutdown, `kubectl apply` under `k8s/tls` or `k8s/tunnel-agent` or `k8s/pocket-id` | **never unattended** — queued in `overlord.md` § Ask the owner; hook H4 blocks the command shape. **An attended session may execute a staged A2 after the owner's explicit go for that row, and records the go in the row** *(clarified 2026-09-30 after the nas3 power-on)*; the attended overlord may hand that go to a `worker` subagent as `GO ask #N: "<verbatim>"` + `RUN:` exact commands, and the worker runs only those *(2026-10-01)*. With H4-ask installed the A2 command itself raises a permission prompt on the owner's phone; his approval there is the go and is recorded as a `hook-ask:H4` drift line, a decline leaves it staged *(review 8, 2026-10-05)* |

Staging is the pattern: an unattended run stages the irreversible thing (a `_TO_DELETE` folder, a
prepared manifest, a drafted DNS change) and the human executes it.

**The gate sits with the reviewer, not the worker** *(the owner, 2026-10-02)*: the worker can make
changes; what a change needs before it runs is decided on the review side (nothing for A1, a
specialist's `SIGN:` for A1s, the owner's go for A2). The worker still knows what it is carrying out — it
looks at the target before removing or stopping anything and raises a mismatch instead of running.

**The harness classifier (attended sessions).** Interactive sessions run in Claude Code auto mode: a
classifier reads the owner's messages and the agents' tool calls — not our prose, not tool output — and
blocks destructive shapes it cannot tie to his words or to its rules. A denial is never routed around:
stop, report the reason verbatim, leave it to the owner. *(10-02: it denied the **spawn** of a worker
briefed to delete a Job; "Go on both" named nothing, and a go quoted by an agent is agent text.)*
Two consequences: (1) the estate is described to it in `~/.claude/settings.json` → `autoMode`
(single-tenant homelab + one allow rule for named pod/Job deletes) — the owner's file, applied by him,
text in `state/briefs/80-automode-estate.md`; (2) an **A2 go has to name the action in the owner's own
words** ("go, delete the old photos PVC") — an ask ends with a suggested reply phrase, and if a bare
"go" is denied the overlord tells him the phrase rather than retrying. Dispatched overseers run with
permissions skipped, so there the hooks (H4) are the only mechanical gate.
**Bypass considered and dropped (review 8, 2026-10-05).** Hooks and deny rules hold under
`--dangerously-skip-permissions` (overseers prove the hooks daily; a deny was tested), so a bypass lane for the
attended overlord was feasible — but the overlord executes nothing itself, every classifier denial in LORD
sessions landed on a subagent, Remote Control sessions cannot be switched to bypass from the app, and once an
A2 is a tap (H4-ask) the lane would buy only scale-to-zero on a sign, remote shell writes and per-command
latency. Attended sessions stay in auto mode; what the classifier covered alone is now mechanical (H4-ask, H7). *Revisited 2026-10-06 (review 9) after five relayed gos were denied in two days: still dropped — a worker subagent never sees the owner's words, so the fix is the widened `autoMode` block and the sitting, not the lane (spec 80 Log).*
Revisit with the count of classifier denials of *signed or approved* work in LORD sessions at the next review.

## 4. The verification protocol

Every worker or overseer report ends with an **Attestations** table:

| Claim | Verify with | Expected |
|---|---|---|

The overlord reruns each `Verify with` (itself, or via `verifier` on Haiku) **before** it believes the
claim, updates state, or surfaces it to the owner. A claim without a check is "reported, unverified" and
is surfaced as such. Anything surfaced to the owner carries the originating agent's **verbatim** finding
and evidence, not a paraphrase.

## 5. Git flow

- Overseers work on `init/<id>` branches; the overlord fast-forward merges to `main` after gates
  pass and attestations verify. Docs-only or Log-only edits may go straight to `main`.
- Every merge ends with the spec's Status line and Log updated (CLAUDE.md rule 2) — the overseer's
  exit criterion, checked by the overlord.
- Push with `git push origin`: `origin` fetches from nas2 and pushes to **both** nas2 and Forgejo (node1 k3s, namespace `git`; node1's own key registered 2026-09-30 — `git remote -v` shows the second push URL). Forgejo failing after nas2 succeeded is not a blocker (CLAUDE.md rule 3). *(Corrected 2026-10-05, review 7 — this line still said node1 could not push to Forgejo.)*

## 6. Budget

| Run | Default cap |
|---|---|
| one overseer dispatch | `--max-turns 60`, `--max-budget-usd 5` (subscription usage may ignore the dollar cap; turns always bind) |
| specialists / verifier | bounded by the parent |
| overlord idle | **zero** between ticks — woken by events, by the owner, or by the daily triage tick (§7); never a hot loop |

## 7. The tick contract (the one loop — added 2026-09-23, first overmind review)

The framework runs **one cold loop**: a daily triage tick plus event wakes. A tick is the overlord
procedure run headless (`AGENT_ROLE=overlord`), so H1–H5 bind. A tick is a *regulator*: it keeps the
estate near the targets the owner set; it never chooses a target.

| Rule | Detail |
|---|---|
| **Circuit breaker first** | Before anything else the tick runs `agents/bin/ceiling` (sums today's `state/costs.tsv` against `state/ceiling.json`, built 2026-09-25) and exits if it is spent. The ceiling binds **unattended** dispatches only (ROUTING §8, the owner, 2026-09-30); attended (interactive) dispatches are unlimited and always print both cost lines before launch. The ceiling is a file only the owner edits, not a judgment. |
| **Single writer** | Exit if H5 shows another overlord live, interactive or headless. The owner's session always wins. |
| **What a tick may do** | A0 observe → rerun open attestations (verifier, Haiku) → update `overlord.md` → queue asks → dispatch **at most 2** overseers → commit to main. Never A1 fixes by its own hand — two drift lines already show the overlord sliding into worker work. |
| **Backpressure** | No new dispatch while more than **4** Ask-the owner rows are open. Review bandwidth, not agent throughput, is the bottleneck. |
| **Two tries, then ask** | A brief that fails twice (budget-kill, no report, failed attestations) goes to the Ask table — never a third dispatch with a bigger budget. |
| **Done is stated up front** | A brief names the attestations its report must prove. A report without them is "reported, unverified" and counts as a failed try. |
| **Noop is success** | A tick that verified, found nothing to dispatch and nothing to ask writes one *last wake* line to `overlord.md` and exits. It never invents work: initiatives open only from the owner's asks or an alert (spec 80 Q4). |
| **Cadence** | Daily, before the owner's day (the ops-window timers are the precedent), plus event wakes: heartbeat CronJob failure, media-issues escalation, tagged Todoist task, **a CronJob unhealthy per `sensor.k3s_cronjob_health` (no success within 3× its schedule), a mount unit failed at boot (the post-boot check)** *(added 2026-09-30 after the nas3 outage; the sensors come from initiative 20-outage-detection)*. **2026-09-30 status:** timer units written (`hosts/node1/systemd/agent-tick.{service,timer}`, 06:00 America/Chicago); the wrapper `agents/bin/tick` (pull → ceiling → registry → overlord headless on Opus, 40 turns, $5 → ledger row → push) was **refused by the Claude Code auto-mode classifier** ("Create Unsafe Agents") when the overmind tried to write it — the owner allows it or writes it in a non-auto session; until then step 4 is not running. Minutes-scale ticks suit queues that drain themselves; this one drains at the owner's pace. |
| **Transitions, not states** | A tick surfaces what changed since the last tick; it never re-raises an open ask. |

The numbers (2 dispatches, 4 open asks) are starting values — tune them at the first overmind review
after step 4 has run.

## 8. Evaluation (added 2026-09-24, overmind with the owner)

The framework measures itself with files and one command, `agents/bin/eval` (stdlib Python). Nothing
here is a gate on a merge except the gate suite in pre-commit; the rest is evidence for the overlord's
reading of a report and for the overmind's review.

| What | Command | When | Output |
|---|---|---|---|
| **Gate regression** — every real block and every false positive ever recorded, run through the live `guard-bash.sh` | `eval gates` | pre-commit whenever `agents/hooks/` or the cases change; any time | pass/fail per case (`agents/eval/gates/cases.txt`) |
| **Report score** — shape, attestations that *exercise* vs only *inspect*, verify-with commands that would write, reviews implied by the change vs obtained, ask count, secret-shaped strings, run metadata, verifier result | `eval report <report.md>` | overlord, after verifying a report (save the verifier's table as `evals/reports/<stem>.verify.md` first) | `agents/state/evals/reports/<stem>.json` + flags |
| **Golden defects** — frozen inputs from real misses replayed through the persona that should have caught them, at its own model row | `eval golden [--case id] [--persona p]` | overmind review; after any persona edit that claims to fix a miss | `agents/state/evals/golden/<ts>.json`, catch/miss with evidence |
| **Scorecard** — drift by kind per week, gate-suite false positives, dispatch rate and days since the last report, cost per initiative, ask queue age, reports scored, golden catch rate over time | `eval rollup` | overmind review step 2 | `agents/state/evals/SCORECARD.md` |
| **Token ledger** — one row per (session, agent, day, model) from every local transcript (interactive, overseer, subagent, eval): input, 5m/1h cache writes, cache reads, output, thinking, web searches, CLI version, and list cost priced from the dated table `agents/eval/prices.json`; rows outlive pruned transcripts. Report by role, persona, model, initiative, day; also at today's prices for comparisons across price changes | `usage scan` · `usage report` | every `eval rollup` (scorecard section "Usage and cost"); any time | `agents/state/usage.tsv` (committed) |
| **Cost ledger** — one row per dispatch on exit (turns, USD as the CLI reports it, duration, exit subtype, origin), written by `dispatch` itself | — | every dispatch | `agents/state/costs.tsv` (committed; the file step 4's circuit breaker reads). Origin (`attended`/`unattended`, added 2026-09-30) is what the ceiling sums — only unattended runs are limited, attended runs print their cost but are never blocked. |

Rules: a real miss becomes a golden case **before** the persona is edited, and a persona edit that
does not move the catch rate is prose, not a fix. A hook false positive or negative becomes a gate
case in the same commit as the hook change. Eval runs never write drift lines (`AGENT_EVAL=1`).
Estate-specific knobs (section names, implied-review triggers, ask threshold) live in
`agents/eval/config.json`; `EVAL_REPO=<path>` scores reports in the same shape in another repo.

## 9. Session lifecycle (added 2026-09-30, overmind with the owner)

Titles (`agents/prompts/session-title.md`): `* LORD` / `* MIND` = newest open of that role ·
`JOB` = a one-off job running · `? JOB` = waiting on the owner · `✓ …` = finished, do not reopen.

| Rule | Detail |
|---|---|
| **Close marks ✓** | Every LORD / MIND / JOB session retitles itself `✓ …` as its last step and clears its star file. Hooks cannot do it — no shell path renames a claude.ai session — so it is a procedure step. |
| **One-offs are JOBs — and only one-offs** | The overlord sends a standalone one-off (initiative `-`, not an apply) to a fresh `JOB` session (`agents/prompts/job.md`) instead of growing its own context. Initiative work never goes to a JOB: building → `dispatch`; executing (applies, kill tests, a staged A2 on the owner's go) → a `worker` subagent of the attended overlord (§3). *(Narrowed 2026-10-01, overmind with owner: 7 of the day's 8 JOBs carried an initiative id and skipped the cost ledger, the verifier and the merge gate.)* |
| **Work lives in state, not sessions** | Anything still owed is a row in `agents/state/overlord.md` (and on the board). A session's transcript is never the only record — that is what makes archiving safe. |
| **JOBs talk to their parent, never to the owner** | A JOB's A2 or question goes by `send_message` to the starred LORD (`state/sessions/star-LORD`), else to the **DESK**: a persistent Sonnet relay (Haiku until 2026-10-05) (`prompts/desk.md`, id in `state/sessions/desk`) that writes the *Ask the owner* row, pushes to the owner's phone via `agents/bin/push`, and relays his answer verbatim. One queue (*Ask the owner*); the DESK holds no state, and the sweep rotates it weekly. *(2026-10-01, overmind with owner: JOBs were each asking the owner in their own sessions.)* |
| **Daily sweep** | `agents/prompts/sweep.md`, Sonnet (Haiku until 2026-10-05): archive `✓` idle > 12 h (so the owner sees them finish first); archive anything idle > 3 days except working sessions, recording a *Watching* line first for unfinished LORD/MIND/JOB; flag JOBs older than 24 h as stale; log to `state/sweep.log`. |
| **Audit** | The overmind's monthly review reads `sweep.log` and `state/jobs/`: JOBs opened / finished / stale and their cost. Archiving is reversible (`unarchive_session`). |
