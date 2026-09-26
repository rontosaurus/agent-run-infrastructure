# Agent framework — routing, gates, action classes (operational tables)

*The one page every role reads. Rationale and history live in
[`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md). If this file and
the spec disagree, this file is what runs and the spec gets corrected.*

## 1. Roles and models

| Role | Runs as | Model | Tools | Writes |
|---|---|---|---|---|
| **overmind** | interactive session **with the owner**, `/overmind` | Fable | all | `agents/**`, spec 80 |
| **overlord** | interactive session, `/overlord` (later: heartbeat timer) | Opus | read-only + **verification commands** + `agents/bin/*` | `agents/state/overlord.md`, notes, drift, merges |
| **overseer** | headless `claude -p` via `agents/bin/dispatch`, one per initiative | Sonnet (Opus when the brief says `design`) | all, on branch `init/<id>` | the spec it executes, its report |
| **worker** | subagent of an overseer | Sonnet | all except Agent | working tree |
| **scout** | subagent | Haiku | read-only | nothing |
| **verifier** | subagent (overlord or overseer) | Haiku | read-only Bash | nothing |
| **security** | subagent, specialist | Opus | read-only | nothing (returns a review) |
| **on-call** | subagent, specialist | Sonnet | read-only + diagnostics | nothing (returns a diagnosis) |
| **household-impact** | subagent, specialist | Sonnet | read-only | nothing (returns a review) |
| **optimization** | subagent, specialist | Sonnet | read-only | nothing (returns a review) |
| **design-review** | subagent, the F-gate reviewer | Fable | read-only | nothing (returns a verdict) |

Rules of thumb: **reading is Haiku, doing is Sonnet, judging is Opus, designing is Fable.**
A role never calls a model above its row without logging a drift line (`agents/bin/drift`).

## 2. Gates — three classes

**Class H — hook-enforced, mechanical, everywhere.** Enforced by `agents/hooks/*` on every session
on node1, interactive or headless. A model never gets to argue with these.

| # | Rule | Where |
|---|---|---|
| H1 | No `notify.notify`, no `mobile_app_second_phone`, in any command (the no-sends rule) | `guard-bash.sh` |
| H2 | No bare `bws secret list` (must be projected through `jq` to key,id); never `bws` under a project other than `node1` | `guard-bash.sh` |
| H3 | No secret-shaped string in a commit (patterns in the hook); warn when code/manifests change without a spec or doc | `hooks/git/pre-commit` |
| H4 | **Unattended runs** (`AGENT_ROLE` set) may not run A2-class commands at all (list below) | `guard-bash.sh` |
| H5 | Every session registers itself; a session start prints the other live sessions (the 08-11 lesson) | `session-start.sh` |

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
| Any change to the framework itself (`agents/**`, spec 80) — this is overmind territory |

## 3. Action classes

| Class | Meaning | Who may, when |
|---|---|---|
| **A0** read-only | inspect, list, get, diff, dry-run | anyone, anytime |
| **A1** reversible and logged | `rollout restart`, scale, `kubectl apply` of a **reviewed** manifest, edits on a git branch, moves within staging dirs (`_TO_DELETE`), HA `persistent_notification.create` | overseer/worker unattended, **every one recorded in the report** |
| **A2** irreversible | delete (files, PVCs, namespaces, DNS records), decision-log edits, sends to any person, storage/array layout, secret rotation, purchases, `git push --force`, host reboot/shutdown, `kubectl apply` under `k8s/tls` or `k8s/tunnel-agent` or `k8s/pocket-id` | **never unattended** — queued in `overlord.md` § Ask the owner; hook H4 blocks the command shape |

Staging is the pattern: an unattended run stages the irreversible thing (a `_TO_DELETE` folder, a
prepared manifest, a drafted DNS change) and the human executes it.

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
- Push to `origin` (nas2) only; Forgejo is DESKTOP-side until a node1 key is registered.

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
| **Circuit breaker first** | Before anything else the tick runs `agents/bin/ceiling` (sums today's `state/costs.tsv` against `state/ceiling.json`, built 2026-09-25) and exits if it is spent. `dispatch` enforces the same for any unattended caller. The ceiling is a file only the owner edits, not a judgment. |
| **Single writer** | Exit if H5 shows another overlord live, interactive or headless. The owner's session always wins. |
| **What a tick may do** | A0 observe → rerun open attestations (verifier, Haiku) → update `overlord.md` → queue asks → dispatch **at most 2** overseers → commit to main. Never A1 fixes by its own hand — two drift lines already show the overlord sliding into worker work. |
| **Backpressure** | No new dispatch while more than **4** Ask-the owner rows are open. Review bandwidth, not agent throughput, is the bottleneck. |
| **Two tries, then ask** | A brief that fails twice (budget-kill, no report, failed attestations) goes to the Ask table — never a third dispatch with a bigger budget. |
| **Done is stated up front** | A brief names the attestations its report must prove. A report without them is "reported, unverified" and counts as a failed try. |
| **Noop is success** | A tick that verified, found nothing to dispatch and nothing to ask writes one *last wake* line to `overlord.md` and exits. It never invents work: initiatives open only from the owner's asks or an alert (spec 80 Q4). |
| **Cadence** | Daily, before the owner's day (the ops-window timers are the precedent), plus event wakes: heartbeat CronJob failure, media-issues escalation, tagged Todoist task. Minutes-scale ticks suit queues that drain themselves; this one drains at the owner's pace. |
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
| **Cost ledger** — one row per dispatch on exit (turns, USD as the CLI reports it, duration, exit subtype), written by `dispatch` itself | — | every dispatch | `agents/state/costs.tsv` (committed; the file step 4's circuit breaker reads) |

Rules: a real miss becomes a golden case **before** the persona is edited, and a persona edit that
does not move the catch rate is prose, not a fix. A hook false positive or negative becomes a gate
case in the same commit as the hook change. Eval runs never write drift lines (`AGENT_EVAL=1`).
Estate-specific knobs (section names, implied-review triggers, ask threshold) live in
`agents/eval/config.json`; `EVAL_REPO=<path>` scores reports in the same shape in another repo.
