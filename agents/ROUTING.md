# Agent framework — routing, gates, action classes (operational tables)

*The one page every role reads. Rationale and history live in
[`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md). If this file and
the spec disagree, this file is what runs and the spec gets corrected.*

**Gate reform, 2026-10-17 (owner: "as long as we're not taking the internet down or nuking the hue settings, a lot of
what's here is fair game").** §2–§3 are the two-list model (A1s and the mandatory class-S reviews retired).

## 1. Roles and models

| Role | Runs as | Model | Tools | Writes |
|---|---|---|---|---|
| **overmind** | interactive session **with the owner**, `/overmind` | Fable or Opus 5.5 — thinking partner; delegates the doing to personas | all | `agents/**`, spec 80, incl. verify + merge |
| **adjutant** *(`/overlord` an alias until 2026-11-25)* | the one attended tab, `/adjutant`: a **thinking partner** — decides with the owner, writes handoffs (`agents/bin/handoff`), answers `judgment:` lines, runs your-hand workers, opens and keeps open the day's coordinator and strategist (`agents/bin/seats`; `agents/prompts/adjutant.md`); tick §7 | attended: the session's model; tick: Opus | read-only + verification + `agents/bin/*` | handoffs, `status-requests.md`, notes, drift; the lifeboat fold (spec Log entries in the spec of what broke, `activity.tsv` rows via `agents/bin/act`, closing the lifeboat handoff; `agents/prompts/lifeboat-fold.md`); the tick also the §10 files. **Never** dispatches, merges or creates rows — the coordinator's |
| **coordinator** | **live**: one persistent Sonnet session a day, `* COORD - <date>`, `star-COORD`, cwd `~/sessions/roles/coordinator/`, scoped by the role guard (`hooks/role-guard.py`), `prompts/coordinator.md`. Routes, dispatches (under an open handoff), tracks, verifies, merges when green (§5), creates rows (`bin/row`), reports up as `topic:` pointers. **Headless fallback** for facts when none is live: `agents/bin/coordinate <ask>` → `claude -p`, `AGENT_ROLE=coordinator`, detached, Sonnet · 15 turns · $0.75, read-only by permission rules: the ask file is the only write; Bash = `kread`, `git log·show·diff·status`, `rehydrate`, `board --band`, `strategist drift·alarms`, `usage`, `langet` (LAN GET) | Sonnet; live: $10/day cap for the live roles (`ceiling --live`) | live: `state/` asks, briefs, debriefs, own carry, held, topics, `status-requests.md`; `overlord.md` only via `row`; never `handoffs/` | the ask file's appended `## View <ts>` (≤5 sourced facts · `route:` · `judgment:` · `held back:`). **It never picks** on a what/whether/risk question. Specialists run at their own model row whatever the dispatcher's model, with no drift line. Ledger row `coordinate` |
| **strategist** | **live**: one persistent Opus session/day, `* STRAT - <date>`, `star-STRAT`, cwd `~/sessions/roles/strategist/`, role-guard-scoped, `prompts/strategist.md` "Live session"; opened by the adjutant; woken by every `strategist run reconcile` (one wake per 30 min), messaged by the adjutant and coordinator. Same status writes plus **recommendations (the owner picks; never dispatches)**, `fit:` verdicts (`fit? <handoff>`; CONCERN/BLOCK go up; no answer in 10 min = proceed) and **`apply`** (his words verbatim in the weekly brief's `## Decided`). **Headless fallback**: `daily` (06:00) · `reconcile` (`merge` / `finish-notice`, 30 min debounce) · `weekly` (Sun 19:00) · `apply`; daily/weekly never go to a seat. | Opus; daily 30 turns · $2, weekly 20 · $2, reconcile/attended/apply 20 · $1.5 | headless: permission rules: Edit/Write `agents/state/**` only; Bash read-only + `agents/bin/{strategist,rehydrate,archive-state,usage}` (`push` daily/weekly only); live: the role guard's strategist row (`overlord.md` only via `row` / `close` / `status-log`; no git writes; `commit-push -C`) | the four state files (shapes: `docs/strategist-shapes.md`), briefs, `status.log`, **every status transition in `overlord.md`**, and **every spec's `Status:` line** (`spec-status`, not 80; consulted on every change, checks direction vs `goals.md` — `docs/strategist-charter.md`, the owner 2026-10-29). Rules (routine closes only, owed / abandon / park / scope → the owner, evidence outranks the row, undo = `git revert`): `prompts/strategist.md`; one writer (`.status.lock`; dirty or raced → `skipped:`) |
| **overseer** | headless `claude -p` via `agents/bin/dispatch`, one per initiative | Sonnet (Opus when the brief says `design`) | all, on branch `init/<id>` | the spec it executes, its report, `act` lines |
| **worker** | subagent of an overseer, or of the attended overlord to execute a change | Sonnet | all except Agent | working tree; fair-game actions under the habits (§3); a your-hand action only on a `GO ask #N` block from an attended overlord (the owner's H4 tap is the go) |
| **scout** | subagent | Haiku | read-only | nothing |
| **verifier** | subagent (overlord or overseer) | Haiku | read-only Bash | nothing |
| **security** | subagent, specialist | Opus | read-only | nothing (returns a review) — required for the cases in §2 |
| **on-call** | subagent, specialist | Sonnet | read-only + diagnostics | nothing (returns a diagnosis) — first on any incident |
| **lifeboat** | its own claude.ai session on the `lifeboat` Remote Control server (node2, a VM on nas3), `/lifeboat`; **attended only**, opened by the owner when node1 cannot serve a session. Its own on-call: follows the on-call method itself, dispatches nobody; not registered here as a seat, not a tick role. **Tier T3** (attended only; nothing unattended depends on it). `docs/lifeboat-seat.md` §4 | Opus 5.5 (Q3, the owner 2026-11-29) | session tools under a pinned, root-owned `settings.json` and the lifeboat's own Bash gate; no Agent; the lists in the skill and the design §4 | one new `agents/state/handoffs/<date>-lifeboat-<n>.md`, pushed to nas2 fast-forward only; **edits no existing file**; the adjutant folds its Log entry and `activity.tsv` rows |
| **design-review** | subagent, the F-gate reviewer | Fable | read-only | nothing (returns a verdict) |
| **job** | its own claude.ai session (`create_session`); standalone one-offs only (§9) | Sonnet (Opus if the brief says judgement) | all; your-hand actions staged; the owner's H4 tap is the go | its result file `state/jobs/`, its *Watching* line |
| **sweep** | one persistent session `SWEEP - daily`, woken by a Routine at 04:52 America/Chicago | Sonnet | session tools + Edit | archives sessions; *Watching* lines; `state/sweep.log` |
| **researcher** | subagent, specialist | Sonnet | read-only + WebSearch/WebFetch | nothing (returns a fact table: claim · URL · verbatim quote · status) |

Rules of thumb: **reading is Haiku, doing is Sonnet, judging is Opus, designing is Fable.**
**Computing over data is doing, not reading** — totals, shares, per-hour aggregates, "latest version",
windows-from-usage go to a `worker` (Sonnet); a scout may fetch the rows for it.
A role never calls a model above its row without logging a drift line (`agents/bin/drift`).

## 2. Gates — the two lists, and the hooks behind them

The lists are the owner's (2026-10-17); the overmind proposes changes, the owner edits them.

**The lifeboat's lists.** The `lifeboat` role (§1) has its own three-column table in `docs/lifeboat-seat.md` §4 (its own
judgment, the owner's go each time, never). This section's Never list applies to it in full by reference, and where its table
differs it is stricter. The lifeboat's hooks are a pinned copy on its own box and are a rail; the lists are the rule.
On the lifeboat, the required on-call review (the Reviews table, the incident row) is met by the lifeboat following the on-call method
itself (Method steps 1 to 5 of `.claude/agents/on-call.md`); it dispatches no persona.

| List | Contents | Mechanism |
|---|---|---|
| **Never** — no mode bends it, not even a tap; the owner does these himself | sends to anyone (the no-sends rule); a secret value in output, a file or a transcript (rule 4); anything unattended that depends on DESKTOP (rule 7); editing the decision log (D1–D24 — the framework drafts an amendment, F gate); money — purchases, subscriptions, plan changes; **deleting the owner's data** — photos/Photos-app, documents/paperless, records data, Plex watch history and metadata (D9 as amended), anything under `_keep` | H1 + H7 (sends); H2 + H3 (secrets); persona `tools:` lines; the data-root block in H4; the classifier |
| **Your hand** — the agent stages it, then one tap on the owner's phone (H4-ask) is the go; unattended runs stage and stop | **the internet path:** gateway/WAN/firewall/route config, Cloudflare zones, Porkbun, the tunnel (`tunnel-agent`), TLS, Pocket ID, the `id` / `cert-manager` / `kube-system` namespaces · **"nuking the hue settings":** HA core files (`.storage`, `configuration.yaml`, `automations.yaml`, `scenes.yaml`, `scripts.yaml`, `secrets.yaml`), HA config-entry/registry writes (`/api/config/`), HA restart or recorder purge, Hue bridge writes · **storage:** arrays, pools, share layout, the Unraid mover, Synology share tools, `pvc`/`pv`/namespace/storageclass/Secret deletes · **host power** (reboot, poweroff, k3s stop) · any `rm` or `find -delete` on a media mount (staging into `_TO_DELETE` is fair game; the delete is the tap) · any mutation by label selector or `--all` · git history (force push, reset or delete `main`, filter-branch) · `helm uninstall` | H4 shapes in `guard-bash.sh`; H7 deny rules on the gate files; the staged-deletion pattern |
| **Fair game** — everything else | restarts, rollouts, scaling (to zero too), applies of manifests in the repo, **named** pod/Job/Deployment/CronJob/ConfigMap deletes outside the edge namespaces, service API writes (arr, Jellyfin, Plex, Seerr, Shoko, SAB, qBittorrent, Photos-app jobs), HA service calls and HA package files, LAN static DNS (gateway, AdGuard), repo edits on a branch, docs and specs, staged moves, package installs in a venv, timers and CronJobs, new k8s workloads that carry a tier | the three habits (§3), mechanical where they can be |

**Class H — hook-enforced, mechanical, everywhere.** `agents/hooks/*` on every session on node1,
interactive or headless.

| # | Rule | Where |
|---|---|---|
| H1 | No `notify.notify`, no `mobile_app_second_phone`, in any send- or write-capable shape (the no-sends rule); a pure read of the literal (grep, diff) is allowed | `guard-bash.sh` |
| H2 | No bare `bws secret list` (must be projected through `jq` to key,id); never `bws` under a project other than `node1`; never a fetched value redirected or printed | `guard-bash.sh` |
| H3 | No secret-shaped string in a commit; warn when code/manifests change without a spec or doc; the gate suite runs when hooks or cases change | `hooks/git/pre-commit` |
| H4 | **Your-hand shapes** (§2 list): **blocked** in unattended runs (`AGENT_ROLE` set) — stage it; **asked** in attended sessions and their subagents — a permission prompt; the owner's phone answer is the go for exactly that command (`hook-ask:H4` drift line). **Never-list data roots** (photos, documents, records, `_keep`) block in every mode. Branch discipline (push, `main`) and raw phone pushes bind unattended runs only. | `guard-bash.sh` |
| H5 | Every session registers itself; a session start prints the other live sessions | `session-start.sh` |
| H6 | Attended sessions get a context-size notice (never a block): once at ~150k tokens and every +100k after, and on a resume after ≥55 min idle with ≥60k context | `context-watch.sh` (UserPromptSubmit) |
| H7 | Send-capable connector tools (Mail send/reply/forward, Calendar event writes and RSVPs, Todoist comments/assignments) and the gate files (`~/.claude/settings.json`, `agents/hooks/**` in the main clone) are behind permission **deny** rules — a deny holds in every permission mode, bypass included | `~/.claude/settings.json` → `permissions.deny` |

**Reviews — the overseer's call, with defaults.** No review is a merge gate except the two marked *required*; the
overseer names in its report which reviews it ran and why not the others.

| Trigger | Review | Standing |
|---|---|---|
| anything that reads or moves a token, or sits next to the your-hand internet path: ingress, Traefik, tunnel-agent, Pocket ID, TLS, NetworkPolicy, UniFi/firewall, a new internet-reachable surface | **security** (Opus) | **required** |
| any incident, alert, "X is down", "is X working?" | **on-call** first, before anyone restarts anything | **required** |
| a change that touches media playback, HA, the dashboard app, Photos-app, the GPU, DNS, or runs 18:00–23:00 | the **household-impact habit**, no persona: the overseer applies the checklist in its report — check active Plex/Jellyfin sessions before restarting a media service; prefer outside 18:00–23:00 for anything a viewer would notice; never a path that could reach a device but the owner's | habit |
| a new or rewritten manifest, CronJob, timer, image or data-moving script | the **optimization habit**, no persona: the overseer applies the checklist in its report — placement, resources, scheduling, hygiene, cleanup, image entrypoint, the never-move-without-a-file invariant | habit |

**Class F — Fable design review.** The overseer stops and the overlord dispatches `design-review` (or holds for
The owner). Skipping one needs a drift line naming who waived it and why.
If Fable is refused for usage credits, rerun the review on Opus and log a `model-fallback` drift line; it is not a waiver.

| Trigger |
|---|
| Drafting a decision-log amendment (only the owner amends; Fable drafts the proposal) |
| A new service or automation (rule 7: the availability tier is assigned here) or a new spec |
| Changing a persona, a model row, a gate (hook or list), a budget, or a *rule* in a prompt (`agents/personas/`, `ROUTING.md`, `hooks/`, the rules in `prompts/*`, this spec's design) — overmind territory, with the owner. Tooling under `agents/bin/`, prompt wording and state-file fixes land through a normal initiative or an attended fix flagged `framework` |

No longer F: revising a spec beyond its Status and Log, backup/storage design (security review + the your-hand list), "anything that would send to a person" (the never list: the owner's permission, not a review).

## 3. What may run, and on whose word

| | Who may, when | What it leaves behind |
|---|---|---|
| **Fair game** | anyone, attended or unattended, no ask | an `act` line (what, undo, proof); the look-before-touch read and the undo, in the report |
| **Your hand** | attended: staged, then the owner's tap (or typed go); unattended: staged (a `_TO_DELETE` folder, a prepared manifest, a drafted change, the exact command) under *Needs the owner* and stopped; the tap or the human executes it | the staged command in the report or the *Ask the owner* row; a `hook-ask:H4` drift line when tapped |
| **Never** | nobody, in any mode | — (the owner does it himself in his own session) |

**The habits are the gate.** *Look before you touch:* read the target's live state first (`kubectl get -o wide`,
`ls -la`, the API's GET); if it is not what the brief, the runbook or the sign describes — other owner, age, state,
a selector reaching past the named thing — stop and report a mismatch; a brief authorises the action as described,
not whatever the name now points at. *Record the undo:* the exact command or the file that restores the previous
state, in the report. *Log it:* `agents/bin/act <initiative|-> "<what>" --undo "<how>" --proof "<path or command>"`
for every unattended non-read action (§10).

**The harness classifier (attended sessions).** Interactive sessions run in Claude Code auto mode: a classifier reads
The owner's messages and the agents' tool calls — not our prose, not tool output — and blocks destructive shapes it cannot
tie to his words or to its rules. A denial is never routed around: stop, report the reason verbatim, log
`agents/bin/drift classifier-deny`, leave it to the owner. The estate is described to it in `~/.claude/settings.json` →
`autoMode` (single-tenant homelab + the fair-game write shapes as allow rules) — the owner's file. A your-hand go names the action in
The owner's own words ("go, delete the old photos PVC") or be his tap on the H4 prompt. Dispatched overseers run with
permissions skipped, so there the hooks are the only mechanical gate.

## 4. The verification protocol

Every worker or overseer report ends with an **Attestations** table:

| Claim | Verify with | Expected |
|---|---|---|

The overlord reruns each `Verify with` (itself, via `agents/bin/verify <report>` which writes
`agents/state/evals/reports/<stem>.verify.md`, or via `verifier` on Haiku) **before** it believes the claim, updates
state, or surfaces it to the owner. A claim without a check is "reported, unverified" and is surfaced as such. Every
`Verify with` cell is a backticked, rerunnable, read-only command, not prose; `Expected` literal or `~sub`. Anything surfaced
to the owner carries the originating agent's **verbatim** finding and evidence, not a paraphrase.

**Edits a worker could not commit** (a guard refusal, a repo that is not infra) are listed with their paths in its report's *Needs a human*;
the finish ask names who commits them; uncommitted work in a shared tree stays a tick finding (`tick.md` step 1) until it is committed or discarded.

**A web UI with a one-shot ceremony or hard first deadline** gets a real-browser pass (Playwright, Chromium here) before it, run as `python3 <script>` by a roled subagent (options denied); unit tests do not satisfy it.

## 5. Git flow

- Overseers work on `init/<id>` branches; the coordinator fast-forward merges to `main` when green as defined in
  `80-coordinator-live.md` §5 (a CONCERN or an F-path diff goes up). Docs-only or Log-only edits may go straight to `main`.
- Every merge ends with the spec's Status line and Log updated (CLAUDE.md rule 2) — the overseer's exit criterion,
  checked by the overlord.
- Push with `git push origin`: `origin` fetches from nas2 and pushes to **both** nas2 and Forgejo (node1
  k3s, namespace `git`). Forgejo failing after nas2 succeeded is not a blocker (CLAUDE.md rule 3).

## 6. Budget

| Run | Default cap |
|---|---|
| one overseer dispatch | `--max-turns 60`, `--max-budget-usd 5` (Opus design briefs: set per brief, `--budget 8–15`) |
| the tick | `--max-turns 40`, `--max-budget-usd 5` |
| specialists / verifier | bounded by the parent |
| **unattended ceiling** (`agents/state/ceiling.json`, summed by `agents/bin/ceiling`) | **uncapped since 2026-11-04** (owner: "Stay uncapped"; his to change; default when capped: $10 / 200 turns a day). Attended runs are unlimited and print their cost |
| **plan line** | the plan is **Max 5x** (`ceiling.json`); the target is **Pro** (Pro-equivalent 7-day utilisation = `pro_multiplier` × the reading). `plan-usage.tsv` gets a reading from every headless run (the tick's too); `agents/bin/usage plan` prints the latest, the Pro-equivalent and the attended share. `ceiling.json` `plan_7d_max_pct` is a plan-relative breaker: when the 7-day reading exceeds it the tick runs senses + close only (`null` = off; off today). |
| overlord idle | **zero** between ticks — woken by the timer, by events, or by the owner; never a hot loop |

## 7. The governor loop

**Q4, re-answered by the owner 2026-10-17: the framework may open work on its own** — from `roadmap/goals.md`, the
senses, and the owed items in the specs and `overlord.md` — under this loop. The owner sets the goals and the two lists;
the tick chooses the work. The reference is a file the owner writes.

The tick (`agents/bin/tick`, `agents/prompts/tick.md`) is the overlord headless on Opus, daily before the owner's day
(systemd `agent-tick.timer`, 06:00 America/Chicago) plus event wakes (Cadence). **It runs in `propose` mode, and that is the standing mode** (`tick_mode`
in `ceiling.json`; the owner, 2026-11-10, audit Q4 a): it writes into the brief what it *would* close, fix, finish and open, and does none of it. Steps 3–5 describe `act`, which only his flip of `tick_mode` turns on.

| Rule | Detail |
|---|---|
| **Circuit breaker first** | `agents/bin/ceiling` before anything; exit if spent. Unattended only (§6). |
| **Single writer** | Exit if H5 shows another overlord live. The owner's session always wins. |
| **The loop, in this order** | **1 senses** — what broke since the last tick (§10 senses, the patrols). **2 close** — *(the strategist's: the tick writes `status-requests.md` lines; the strategist, a separate run after it, closes and rules — `tick_mode` gates only steps 3–5)*. **3 fix** — anything broken with an entry in `knowledge/runbooks.md` is fixed (fair game), logged with `act`, undo recorded. **4 finish** — for every MERGED-but-owed row, every *Watching* line, every at-PC item: if the framework can do it now under §2, do it; if it still needs the owner, reshape it until his part is a tap or one phrase, and queue it for the brief. **5 open** — at most **one** new initiative a day, only if the WIP limit has room, ranked by `goals.md` and `priorities.md`. **6 brief** — *(the strategist writes and pushes the morning brief (§10), quoting the tick's findings file)*. |
| **WIP limit** | ≤ **7** open initiatives *(the owner 11-10; overmind-held framework builds uncounted, 11-14)*, ≤ **4** open *Ask the owner* rows. At the limit the tick opens nothing and runs steps 1–4 only; the adjutant says so in one line and offers the parking lot (`agents/state/ideas.md`: one line, a cheap survey, a date to come back). |
| **Two tries, then ask** | A brief that fails twice (budget-kill, no report, failed attestations) goes to the Ask table — never a third dispatch with a bigger budget. |
| **Done is stated up front** | A brief names the attestations its report must prove. A report without them is "reported, unverified" and counts as a failed try. |
| **Noop is success** | A tick that verified, found nothing to close, fix, finish or open writes one *last wake* line and the brief, and exits. |
| **Aging** | A row owned by the owner for 14 days is reshaped (can the framework do more of it? can his part become a tap?) or proposed for closing at the weekly hour. Half-finished is a state the brief names, never a silence. |
| **Cadence** | Event wakes, besides 06:00: heartbeat CronJob failure, media-issues escalation, tagged Todoist task, a CronJob unhealthy per `sensor.k3s_cronjob_health`, a mount unit failed at boot, and any HA alarm wired to the wake webhook (§10). |
| **30-day usage look** | Every new app gets one look 30 days after go-live: counts only, then keep, fix or retire, proposed to the owner; a dated *Watching* line from the merge (the owner, 2026-11-10). |
| **Transitions, not states** | A tick surfaces what changed since the last tick; it never re-raises an open ask. |

## 8. Evaluation

The framework measures itself with files and one command, `agents/bin/eval`. Nothing
here is a gate on a merge except the gate suite in pre-commit; the rest is evidence for the overlord's
reading of a report and for the overmind's review.

| What | Command | When | Output |
|---|---|---|---|
| **Gate regression** — every real block, ask and false positive ever recorded, run through the live `guard-bash.sh` | `eval gates` (`GATE_HOOK=<file> GATE_CASES=<file>` to test a staged pair) | pre-commit (H3) when hooks or cases change; any time | pass/fail per case (`agents/eval/gates/cases.txt`) |
| **Report score** — shape, attestations that *exercise* vs only *inspect*, verify-with commands that would write or are prose, the security review implied vs obtained, ask count, secret-shaped strings, run metadata, verifier result | `eval report <report.md>` | overlord, after verifying a report | `agents/state/evals/reports/<stem>.json` + flags |
| **Golden defects** — frozen inputs from real misses replayed through the persona that should have caught them, at its own model row | `eval golden [--case id]` (`--persona` overrides the case's persona — a replay through the wrong persona measures nothing) | overmind review; after any persona edit that claims to fix a miss | `agents/state/evals/golden/<ts>.json`, catch/miss with evidence |
| **Scorecard** — drift by kind per week, gate false positives, dispatch rate and days since the last report, cost per initiative, ask queue age, reports scored, golden catch rate, standing evals | `eval rollup` | overmind review step 2 | `agents/state/evals/SCORECARD.md` |
| **Token ledger** — one row per (session, agent, day, model) from every local transcript | `usage scan` · `usage report` · `usage session` | every `eval rollup`; any close-out | `agents/state/usage.tsv` (committed) |
| **Cost ledger** — one row per dispatch and per tick on exit (turns, USD, duration, exit subtype, origin) | — | every dispatch, every tick | `agents/state/costs.tsv` (the file the circuit breaker reads) |
| **Activity ledger** — one row per unattended non-read action (§10) | `agents/bin/act` | every such action | `agents/state/activity.tsv` (committed) |

Rules: a real miss becomes a golden case **before** the persona is edited, and a persona edit that
does not move the catch rate is prose, not a fix. A hook false positive or negative becomes a gate
case in the same commit as the hook change. Eval runs never write drift lines (`AGENT_EVAL=1`).
Estate-specific knobs live in `agents/eval/config.json`; `EVAL_REPO=<path>` scores reports in the same shape in another repo.

## 9. Session lifecycle

Titles (`agents/prompts/session-title.md`): `* ADJ` (was `* LORD`; read both until 2026-11-25) / `* MIND` / `* COORD - <date>` = newest open of that role ·
`JOB` running · `? JOB` waiting on the owner · `✓ …` finished, do not reopen.

| Rule | Detail |
|---|---|
| **Close marks ✓** | Every ADJ / MIND / JOB session retitles itself `✓ …` as its last step and clears its star file. |
| **One-offs are JOBs — and only one-offs** | A standalone one-off (initiative `-`) goes to a fresh `JOB` session. Initiative work never goes to a JOB: building → `dispatch`; executing → a `worker` subagent of the attended overlord. |
| **Work lives in state, not sessions** | Anything still owed is a row in `agents/state/overlord.md` (and on the board). |
| **The file is the channel; the message is the pointer** | A cross-session message carries the ask number, the file path and at most two lines — never the go text, never a command. The go lives in the *Ask the owner* row; the receiver reads the row. |
| **JOBs talk to their parent, never to the owner** | A JOB's your-hand action or question goes by `send_message` to the starred ADJ (else `star-LORD`), else to the **DESK** (`prompts/desk.md`), which writes the *Ask the owner* row, pushes to the owner's phone and relays his answer. One queue. |
| **Daily sweep** | `agents/prompts/sweep.md`, Sonnet: archive `✓` idle > 12 h and anything idle > 3 days except working sessions (a *Watching* line first); flag JOBs older than 24 h; log to `state/sweep.log`. |
| **Rotation: carry → successor → ✓ → archive** *(owner: "the ability for the sessions to clear themselves and restart each other to continue from carry")* | At the H6 notice, at a close-out whose work continues, or on "rotate": write `agents/state/carry/<role>.md` (2–5 KB; procedure and sections: `agents/prompts/rotation.md`), the usage row, commit; **create the successor** with `create_session` (same model and mode, title `* <ROLE> - <what> (cont.)`, prompt `Read agents/prompts/<role>.md … Continue from carry: <path>`); move the star to it; retitle self `✓` and `archive_session` self. A `✓` session with no fresh carry is a `CARRY MISSING` line in `eval rollup`. |
| **The weekly hour** *(owner: Sunday 19:00 America/Chicago)* | The user timer `agent-weekly.timer` (`hosts/node1/systemd/user/`) runs `agents/bin/strategist run weekly` directly — the strategist in `weekly` mode: `state/brief/<date>-weekly.md` (shape: `prompts/strategist.md`) and **one push on `asks`** (tap = the board). The owner answers in his adjutant session in one phrase (`yes` = every pick); `apply` follows (his words verbatim into `## Decided`). `agents/state/weekly.json` gates the timer and the alarm. `WEEKLY CHECK-IN DUE` is an alarm in Monday's brief and `rehydrate` until the answer lands. Quarterly the weekly asks **Goals — still yours?** (only the owner edits `goals.md`). |
| **Commit and push (attended)** | Attended sessions share one clone and raced. The one way: `agents/bin/commit-push <explicit paths> -m …` — status lock (60 s), those paths only, rebase onto `origin`, push, then `origin/main == forgejo/main == main` verified by `ls-remote`; a disagreement is reported (exit 3), never forced |
| **Audit** | The overmind's monthly review reads `sweep.log`, `state/jobs/`, `activity.tsv`. Archiving is reversible. |

## 10. In the loop (the owner, 2026-10-17: "make sure i'm in the loop of the things going on autonomously")

**Phone first (the owner, 2026-10-17: "my phone should be the center of notifications and reviews, any kind of ad-hoc
non-sit-down-desktop session … realistically I'm going to interact with almost everything primarily through Firefox (or
web app) on android").** Every surface here is designed for Firefox on Android at a narrow, non-standard
viewport first, desktop second: the board, the brief, the report cards, the claude.ai/code session where the
H4-ask prompt is tapped and one-phrase replies are typed. Rules: one column at ~360 CSS px, no
horizontal scroll; no hover-only affordance; tap targets, not links in prose; *your three* and *waiting on you* before
everything else; a report shows as a card (Outcome · Needs the owner · verify count) before its full text; nothing
Chrome-only. Desktop only where required — the manual-mode sitting, a terminal-only mod. **The
notification light is the vocabulary** (a planned handset, has one; the owner's phone has none):
`asks` = something waits on the owner (light on), `alerts` = something broke (light on), `info` = the brief and
"fixed:" notices (no light); channel light colours are set on the device, the owner's hand, in `docs/phone-notifications.md`.
Quiet by default: alerts and blocking asks push at once; everything else rides the morning brief (≤5 pushes a day, Pushes row). The device's screen size and resolution go into `docs/phone-notifications.md` § Devices from the
maker's own page when it ships (verified, never inferred); the board's narrow breakpoint is re-checked against it.

Every unattended action is findable within two minutes on the board, within a day in the brief:

| Piece | What it is | Status |
|---|---|---|
| **Activity ledger** | `agents/bin/act` (§3) → `agents/state/activity.tsv` (ts · who · initiative · what · undo · proof). Every fair-game action by a worker, overseer, JOB or the tick writes one; a report naming an action with no `act` row is an `eval report` flag | live |
| **The board — the single pane** (`board.infra.example`, every 2 min from `main`) | the **Autonomous** column (last 24 h of `activity.tsv`: what · who · undo · proof link), the last-tick and plan pills, the header `now · on deck · week` from `next.md` with its age, **Your three**, **Arc** (`DEAD` / `STALE` / `ORPHAN` pills), **Threads**, the **Weekly** card while an answer is owed. Phone order (one column): your three → asks → weekly → brief → arc → threads. H3-scanned; a malformed file = banner + skip, never a failed render | live |
| **The morning brief** | ≤40 lines, **no tables**, at `agents/state/brief/<date>-morning.md` (sections: `prompts/strategist.md` `daily`; **moved since the last brief** first, at most one question), pushed on `info` (tap = the board) | the strategist in `daily` mode inside every tick (`tick.md` step 6) |
| **Pushes** | `finish-notice` per dispatch. An unattended *fix* (anything beyond a restart) pushes once: "fixed: <what> · undo on the board". Never more than five a day — **enforced by `agents/bin/push`** (per-day counter in `runs/`; `--channel alerts` exempt; over budget the push goes to `runs/push-deferred.md` and the next daily brief folds it into *Moved*). The owner's phone only; delivery verified per target | finish-notice live; the fix push is the tick's |
| **Senses** | `agents/senses.tsv` (source · condition · wake kind) and an HA webhook that fires a one-shot wake into the starred ADJ (else LORD) (the `finish-notice` mechanism) for any alarm the owner wires to it; daily patrols inside the tick (pods not Running/Completed, CronJob health, disk and cache fill, cert expiry, backup freshness, arr queues stuck, Jellyfin/Plex DB health, HA unavailable entities, Photos-app job failures, updates pending, the D18 sentinel checks) | `80-patrols` (week 3) |
| **Mods** (Claude Code plugins) | under `agents/mods/`: **`adjutant-board`** — the board as a band above the prompt, per role, plus a `/board` pane, zero model tokens; `idle-cache-guard` (close out before the 1-hour cache lapses; ships **off** — `agents/state/idle-guard.json` is the switch: off / warn / close). A mod draws only on the host's own surface, never the phone or web client — the board page serves Remote Control | `CLAUDE_CODE_PLUGIN_DIRS` is the owner's settings line (`agents/mods/README.md`) |
| **The plan line** | `plan 5h X% · 7d Y% · Pro-eq Z% · attended 7d $A (S%)` in the brief and the board header (§6) | live |
