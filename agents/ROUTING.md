# Agent framework — routing, gates, action classes (operational tables)

*The one page every role reads. Rationale and history live in
[`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md). If this file and
the spec disagree, this file is what runs and the spec gets corrected.*

**Gate reform, 2026-10-17 (owner: "as long as we're not taking the internet down or nuking the hue settings, a lot of
what's here is fair game").** §2 and §3 are the two-list model; the A1s class and the mandatory class-S reviews are
retired; §7 is the governor loop (Q4 re-answered); §10 is new. Design and evidence: `agents/state/briefs/80-second-brain.md`.
The hook, settings and tick that make §2 and §7 mechanical were installed on the owner's instruction on 2026-10-18
(`agents/state/briefs/80-sitting.md`): the reformed H4 and H7 are live and the tick runs daily.

## 1. Roles and models

| Role | Runs as | Model | Tools | Writes |
|---|---|---|---|---|
| **overmind** | interactive session **with the owner**, `/overmind` | the model the owner's session runs — Fable or Opus (Q1, 2026-09-30) | all | `agents/**`, spec 80 |
| **adjutant** *(was "overlord" until 2026-10-25; `/overlord` and the word "overlord" stay aliases until 2026-11-25; `80-adjutant`, the owner 10-25)* | the one attended tab (Q1), `/adjutant`: a **thinking partner** — it judges and decides with the owner, asks the coordinator for facts, the strategist keeps state (`agents/prompts/adjutant.md`); headless as the **tick** (`agents/bin/tick`, §7) | attended: the session's model (Q1); tick: Opus | read-only + verification commands + `agents/bin/*`; the tick additionally runs the loop in §7 | `agents/state/overlord.md` (**creates** rows and asks, appends progress — status transitions are the strategist's), `status-requests.md`, notes, drift, merges; the tick also the §10 files |
| **coordinator** *(`80-adjutant`, 10-25)* | **headless per ask** (the owner 10-22), `agents/bin/coordinate <ask file>` → `claude -p`, `AGENT_ROLE=coordinator`, `agents/prompts/coordinator.md`. Detached by default (`--wait N`, cap 100 s); `--sync` for callers that can wait | Sonnet; 15 turns · $0.75 | **read-only by permission rules** (`dontAsk`): Read/Grep/Glob in the repo, `Edit`/`Write` on the ask file itself and nothing else; Bash = `kubectl get·describe·logs` (no secrets, no `-o yaml/json`), `git log·show·diff·status`, `rehydrate`, `board --band`, `strategist drift·alarms`, `usage report·session·plan`, `agents/bin/langet` (GET to `*.infra.example` / `192.0.2.x.y` only — no `curl`). No dispatch, push, git write or state row | the ask file `agents/state/asks/<date>-<n>-<slug>.md`, appended `## View <ts>`: ≤5 sourced facts · `route:` · `judgment:` lines · `held back:`. **It never picks** on a what/whether/risk question. A kill or a damaged file restores the ask from its snapshot (`runs/coordinate-*.orig`); ledger row `coordinate` in `costs.tsv` (counts toward the ceiling only when unattended) |
| **strategist** *(built 10-18; **single writer of status since 2026-10-25**, `80-status-owner`, the owner 10-22)* | a **procedure** (`agents/prompts/strategist.md`), headless as `AGENT_ROLE=strategist` via `agents/bin/strategist run`: `daily` (06:00, after the tick) · `reconcile` (`merge` / `finish-notice`, debounced 30 min; "strategist, reconcile" / "what's actually open") · `weekly` (Sun 19:00); `attended` / `apply` read by the overlord. Mechanical half: `strategist arc·lint·alarms·drift·close·status-log·run` | Opus; daily/weekly 20 turns · $2, reconcile/attended 20 · $1.5 | permission rules, not a hook (`dontAsk`): Edit/Write `agents/state/**` only; Bash read-only + `agents/bin/{strategist,rehydrate,archive-state,usage}` (`push` in daily/weekly only; never secrets, `ceiling.json`, `briefs/`, `carry/`, `sessions/`); `guard-bash.sh` treats the unknown role as unattended | the four state files, briefs, `status.log`, and **every status transition in `overlord.md`** (close, blocked marks, dropped *Watching*, archived asks). Routine closes only (`drift` tags them `[routine]`: status leads with DONE/MERGED…, verify, no open word anywhere); one writer at a time (`.status.lock`, `agents/bin/status-lock`; a dirty or raced `overlord.md` → `skipped:` in the ledger, no commit); owed / abandon / park / scope → the owner. Evidence outranks the row; one `status:` line per write; undo = `git revert` |
| **overseer** | headless `claude -p` via `agents/bin/dispatch`, one per initiative | Sonnet (Opus when the brief says `design`) | all, on branch `init/<id>` | the spec it executes, its report, `act` lines |
| **worker** | subagent of an overseer, or of the attended overlord to execute a change | Sonnet | all except Agent | working tree; fair-game actions on its own under the habits (§3); a your-hand action only on a `GO ask #N` block from an attended overlord, where the owner's tap on the H4 prompt is the go |
| **scout** | subagent | Haiku | read-only | nothing |
| **verifier** | subagent (overlord or overseer) | Haiku | read-only Bash | nothing |
| **security** | subagent, specialist | Opus | read-only | nothing (returns a review) — required for the cases in §2 |
| **on-call** | subagent, specialist | Sonnet | read-only + diagnostics | nothing (returns a diagnosis) — first on any incident |
| **household-impact** | subagent, specialist | Sonnet | read-only | nothing (returns a review) — a second read when the overseer wants one; its checklist is a habit |
| **optimization** | subagent, specialist | Sonnet | read-only | nothing (returns a review) — a second read on a new image or a data-moving script; its checklist is the overseer's |
| **design-review** | subagent, the F-gate reviewer | Fable | read-only | nothing (returns a verdict) |
| **job** | its own claude.ai session, started by the overlord with `create_session`; standalone one-offs only, initiative always `-` | Sonnet (Opus if the brief says judgement) | all; your-hand actions staged, the H4 prompt on the owner's phone is the go | its result file `state/jobs/`, its *Watching* line |
| **sweep** | one persistent session `SWEEP - daily`, woken by a Routine at 04:52 America/Chicago | Sonnet | session tools + Edit | archives sessions; *Watching* lines; `state/sweep.log` |
| **researcher** | subagent, specialist | Sonnet | read-only + WebSearch/WebFetch | nothing (returns a fact table: claim · URL · verbatim quote · status) |

Rules of thumb: **reading is Haiku, doing is Sonnet, judging is Opus, designing is Fable.**
**Computing over data is doing, not reading** — totals, shares, per-hour aggregates, "latest version",
windows-from-usage go to a `worker` (Sonnet); a scout may fetch the rows for it *(review 4, 2026-09-30:
golden `scout-hour-aggregation` — Haiku scout missed before AND after a persona edit, Sonnet scout and
Sonnet worker both caught)*.
A role never calls a model above its row without logging a drift line (`agents/bin/drift`).

## 2. Gates — the two lists, and the hooks behind them

Everything not on a list is **fair game** for any role, attended or unattended, under three habits. The lists are
The owner's (2026-10-17); the overmind proposes changes, the owner edits them.

| List | Contents | Mechanism |
|---|---|---|
| **Never** — no mode bends it, not even a tap; the owner does these himself | sends to anyone (the no-sends rule); a secret value in output, a file or a transcript (rule 4); anything unattended that depends on DESKTOP (rule 7); editing the decision log (D1–D24 — the framework drafts an amendment, F gate); money — purchases, subscriptions, plan changes; **deleting the owner's data** — photos/Photos-app, documents/paperless, records data, Plex watch history and metadata (D9 as amended), anything under `_keep` | H1 + H7 (sends); H2 + H3 (secrets); persona `tools:` lines; the data-root block in H4 (blocks in every mode); the classifier |
| **Your hand** — the agent stages it, then one tap on the owner's phone (H4-ask) is the go; unattended runs stage and stop | **the internet path:** gateway/WAN/firewall/route config, Cloudflare zones, Porkbun, the tunnel (`tunnel-agent`), TLS, Pocket ID, the `id` / `cert-manager` / `kube-system` namespaces · **"nuking the hue settings":** HA core files (`.storage`, `configuration.yaml`, `automations.yaml`, `scenes.yaml`, `scripts.yaml`, `secrets.yaml`), HA config-entry/registry writes (`/api/config/`), HA restart or recorder purge, Hue bridge writes · **storage:** arrays, pools, share layout, the Unraid mover, Synology share tools, `pvc`/`pv`/namespace/storageclass/Secret deletes · **host power** (reboot, poweroff, k3s stop) · any `rm` or `find -delete` on a media mount (staging into `_TO_DELETE` is fair game; the delete is the tap) · any mutation by label selector or `--all` · git history (force push, reset or delete `main`, filter-branch) · `helm uninstall` | H4 shapes in `guard-bash.sh` (the reformed hook is `briefs/80-sitting/guard-bash.sh` until installed); H7 deny rules on the gate files; the staged-deletion pattern |
| **Fair game** — everything else | restarts, rollouts, scaling (to zero too), applies of manifests in the repo, **named** pod/Job/Deployment/CronJob/ConfigMap deletes outside the edge namespaces, service API writes (arr, Jellyfin, Plex, Seerr, Shoko, SAB, qBittorrent, Photos-app jobs), HA service calls and HA package files, LAN static DNS (gateway, AdGuard), repo edits on a branch, docs and specs, staged moves, package installs in a venv, timers and CronJobs, new k8s workloads that carry a tier | the three habits, each mechanical where it can be: **look before you touch** (read the target first; a mismatch is a stop, never a guess), **record the undo** (one line in the report), **log it** (`agents/bin/act`, §10) |

**Class H — hook-enforced, mechanical, everywhere.** Enforced by `agents/hooks/*` on every session on node1,
interactive or headless. A model never gets to argue with these.

| # | Rule | Where |
|---|---|---|
| H1 | No `notify.notify`, no `mobile_app_second_phone`, in any send- or write-capable shape (the no-sends rule); a pure read of the literal (grep, diff) is allowed *(review 7; in the reformed hook)* | `guard-bash.sh` |
| H2 | No bare `bws secret list` (must be projected through `jq` to key,id); never `bws` under a project other than `node1`; never a fetched value redirected or printed | `guard-bash.sh` |
| H3 | No secret-shaped string in a commit; warn when code/manifests change without a spec or doc; the gate suite runs when hooks or cases change | `hooks/git/pre-commit` |
| H4 | **Your-hand shapes** (§2 list): **blocked** in unattended runs (`AGENT_ROLE` set) — stage it; **asked** in attended sessions and their subagents — the hook returns a permission prompt and the owner's answer on his phone is the go for exactly that command (`hook-ask:H4` drift line). **Never-list data roots** (photos, documents, records, `_keep`) block in every mode. Branch discipline (push, `main`) and raw phone pushes bind unattended runs only. *Reformed 2026-10-17; live since the 2026-10-18 sitting* | `guard-bash.sh` |
| H5 | Every session registers itself; a session start prints the other live sessions (the 08-11 lesson) | `session-start.sh` |
| H6 | Attended sessions get a context-size notice (never a block): once at ~150k tokens and every +100k after, and on a resume after ≥55 min idle with ≥60k context | `context-watch.sh` (UserPromptSubmit) |
| H7 | Send-capable connector tools (Mail send/reply/forward, Calendar event writes and RSVPs, Todoist comments/assignments) and the gate files (`~/.claude/settings.json`, `agents/hooks/**` in the main clone) are behind permission **deny** rules — a deny holds in every permission mode, bypass included *(review 8; the owner's hand, in the sitting)* | `~/.claude/settings.json` → `permissions.deny` |

**Reviews — the overseer's call, with defaults.** No review is a merge gate except the two marked *required*; the
overseer names in its report which reviews it ran and why not the others.

| Trigger | Review | Standing |
|---|---|---|
| anything that reads or moves a token, or sits next to the your-hand internet path: ingress, Traefik, tunnel-agent, Pocket ID, TLS, NetworkPolicy, UniFi/firewall, a new internet-reachable surface | **security** (Opus) | **required** |
| any incident, alert, "X is down", "is X working?" | **on-call** first, before anyone restarts anything | **required** |
| a change that touches media playback, HA, the dashboard app, Photos-app, the GPU, DNS, or runs 18:00–23:00 | the **household-impact habit**: check active Plex/Jellyfin sessions before restarting a media service; prefer outside 18:00–23:00 for anything a viewer would notice; never a path that could reach a device but the owner's. Run the persona only for a second read on *who* is affected | habit |
| a new or rewritten manifest, CronJob, timer, image or data-moving script | the **optimization checklist** (the persona's list: placement, resources, scheduling, hygiene, cleanup, image entrypoint, the never-move-without-a-file invariant) applied by the overseer; the persona for a second read on a new image or a mover | habit |

**Class F — Fable design review.** The overseer stops and the overlord dispatches `design-review` (or holds for
The owner). Skipping one is allowed **only** with a drift line naming who waived it and why. *Narrowed 2026-10-17:*

| Trigger |
|---|
| Drafting a decision-log amendment (only the owner amends; Fable drafts the proposal) |
| A new service or automation (rule 7: the availability tier is assigned here) or a new spec |
| Changing a persona, a model row, a gate (hook or list), a budget, or a *rule* in a prompt (`agents/personas/`, `ROUTING.md`, `hooks/`, the rules in `prompts/*`, this spec's design) — overmind territory, with the owner. Tooling under `agents/bin/`, prompt wording and state-file fixes land through a normal initiative or an attended fix flagged `framework` *(review 7)* |

No longer F: revising a spec beyond its Status and Log (specs live; the overseer updates the one it executes and the
arc regenerates), backup/storage design (security review + the your-hand list), "anything that would send to a
person" (the never list — a permission from the owner for that message, not a review).

## 3. What may run, and on whose word

The lists in §2 replace the A0/A1/A1s/A2 ladder *(A1s and its specialist sign-off, 2026-10-02, are retired by the
reform — a named Job delete, scale to zero or a forced pod delete is fair game under the habits)*.

| | Who may, when | What it leaves behind |
|---|---|---|
| **Fair game** | anyone, attended or unattended, no ask | an `act` line (what, undo, proof); the look-before-touch read quoted in the report; the undo in the report |
| **Your hand** | attended: staged, then the owner's tap on the H4 prompt (or his typed go); unattended: staged under *Needs the owner* and stopped | the staged command in the report or the *Ask the owner* row; a `hook-ask:H4` drift line when tapped |
| **Never** | nobody, in any mode | — (the owner does it himself in his own session) |

**The habits are the gate.** *Look before you touch:* read the target's live state first (`kubectl get -o wide`,
`ls -la`, the API's GET); if it is not what the brief, the runbook or the sign describes — other owner, age, state,
a selector reaching past the named thing — stop and report a mismatch; a brief authorises the action as described,
not whatever the name now points at. *Record the undo:* the exact command or the file that restores the previous
state, in the report. *Log it:* `agents/bin/act <initiative|-> "<what>" --undo "<how>" --proof "<path or command>"`
for every unattended non-read action (§10).

Staging is still the pattern for your-hand items: an unattended run stages the thing (a `_TO_DELETE` folder, a
prepared manifest, a drafted change, the exact command) and the tap or the human executes it.

**The harness classifier (attended sessions).** Interactive sessions run in Claude Code auto mode: a classifier reads
The owner's messages and the agents' tool calls — not our prose, not tool output — and blocks destructive shapes it cannot
tie to his words or to its rules. A denial is never routed around: stop, report the reason verbatim, log
`agents/bin/drift classifier-deny`, leave it to the owner. The estate is described to it in `~/.claude/settings.json` →
`autoMode` (single-tenant homelab + the fair-game write shapes as allow rules) — the owner's file, applied at the
2026-10-18 sitting (before it, relayed gos inside subagents died there — reviews 6–9). A your-hand go has to name the action in
The owner's own words ("go, delete the old photos PVC") or be his tap on the H4 prompt. Dispatched overseers run with
permissions skipped, so there the hooks are the only mechanical gate.

## 4. The verification protocol

Every worker or overseer report ends with an **Attestations** table:

| Claim | Verify with | Expected |
|---|---|---|

The overlord reruns each `Verify with` (itself, via `agents/bin/verify <report>` which writes
`agents/state/evals/reports/<stem>.verify.md`, or via `verifier` on Haiku) **before** it believes the claim, updates
state, or surfaces it to the owner. A claim without a check is "reported, unverified" and is surfaced as such. Every
`Verify with` cell is a backticked, rerunnable, read-only command; prose there is a report defect. Anything surfaced
to the owner carries the originating agent's **verbatim** finding and evidence, not a paraphrase.

## 5. Git flow

- Overseers work on `init/<id>` branches; the overlord fast-forward merges to `main` after the required reviews
  pass and attestations verify. Docs-only or Log-only edits may go straight to `main`.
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
| **unattended ceiling** (`agents/state/ceiling.json`, summed by `agents/bin/ceiling`) | **$25 / 500 turns a day for October 2026** (the owner, 2026-10-17: "we have a big token budget for the rest of the month"); back to $10 / 200 on 2026-11-01 unless he says otherwise. Attended runs are unlimited and print their cost |
| **plan line** (percentage based; the owner 2026-10-17: "currently on max 20x but targeting pro long-term") | the plan is **Max 20x**; the target is **Pro** (Max 20x = 20 × Pro's limits, so the Pro-equivalent 7-day utilisation is 20 × the reading). `plan-usage.tsv` gets a reading from every headless run, the tick's included (daily at 06:00); `agents/bin/usage plan` prints the latest reading, the Pro-equivalent and the attended share; the brief and the board carry the line. `ceiling.json` `plan_7d_max_pct` is a plan-relative breaker: when the 7-day reading exceeds it the tick runs senses + close only (`null` = off; **October: off**). Built by `80-rotation-and-plan` |
| overlord idle | **zero** between ticks — woken by the timer, by events, or by the owner; never a hot loop |

## 7. The governor loop (replaces the tick contract; Q4 re-answered 2026-10-17)

**Q4, re-answered by the owner 2026-10-17: the framework may open work on its own** — from `roadmap/goals.md`, the
senses, and the owed items in the specs and `overlord.md` — under this loop. The owner sets the goals and the two lists;
the tick chooses the work. The 2026-09-23 reading ("a regulator, not a reference-setter") still holds in the only way
that matters: the reference is a file the owner writes.

The tick (`agents/bin/tick`, `agents/prompts/tick.md`) is the overlord headless on Opus, once a day before the owner's day
(systemd `agent-tick.timer`, 06:00 America/Chicago) plus event wakes. **It runs in `propose` mode first** (`tick_mode`
in `ceiling.json`): it reads, verifies, and writes into the brief what it *would* close, fix, finish and open — it
opens nothing and fixes nothing until the owner flips `tick_mode` to `act`.

| Rule | Detail |
|---|---|
| **Circuit breaker first** | `agents/bin/ceiling` before anything; exit if spent. Unattended only (§6). |
| **Single writer** | Exit if H5 shows another overlord live. The owner's session always wins. |
| **The loop, in this order** | **1 senses** — what broke since the last tick (§10 senses, the patrols). **2 close** — *(moved to the strategist, 2026-10-25: the tick writes `status-requests.md` lines; the strategist, a separate run after the tick, closes and rules — `tick_mode` gates only steps 3–5)*. **3 fix** — anything broken with an entry in `knowledge/runbooks.md` is fixed (fair game), logged with `act`, undo recorded. **4 finish** — for every MERGED-but-owed row, every *Watching* line, every at-PC item: if the framework can do it now under §2, do it; if it still needs the owner, reshape it until his part is a tap or one phrase, and queue it for the brief. **5 open** — at most **one** new initiative a day, only if the WIP limit has room, ranked by `goals.md` and `priorities.md`. **6 brief** — *(moved to the strategist: it writes and pushes the morning brief (§10), quoting the tick's findings file)*. |
| **WIP limit** | ≤ **5** open initiatives, ≤ **4** open *Ask the owner* rows. At the limit the tick opens nothing and runs steps 1–4 only; the attended overlord says so in one line when asked for more and offers the parking lot (`agents/state/ideas.md`: one line, a cheap survey, a date to come back). **One exemption: `80-status-owner`** does not count against the limit and may be dispatched while it is full — it exists to close stale rows, and the limit was blocking the one initiative that reduces the load (overmind 2026-10-25, owner: "make all four changes"). The exemption ends when it merges. |
| **Two tries, then ask** | A brief that fails twice (budget-kill, no report, failed attestations) goes to the Ask table — never a third dispatch with a bigger budget. |
| **Done is stated up front** | A brief names the attestations its report must prove. A report without them is "reported, unverified" and counts as a failed try. |
| **Noop is success** | A tick that verified, found nothing to close, fix, finish or open writes one *last wake* line and the brief, and exits. |
| **Aging** | A row owned by the owner for 14 days is reshaped (can the framework do more of it? can his part become a tap?) or proposed for closing at the weekly hour. Half-finished is a state the brief names, never a silence. |
| **Cadence** | Daily 06:00, plus event wakes: heartbeat CronJob failure, media-issues escalation, tagged Todoist task, a CronJob unhealthy per `sensor.k3s_cronjob_health`, a mount unit failed at boot, and any HA alarm wired to the wake webhook (§10). |
| **Transitions, not states** | A tick surfaces what changed since the last tick; it never re-raises an open ask. |

## 8. Evaluation (added 2026-09-24, overmind with the owner)

The framework measures itself with files and one command, `agents/bin/eval` (stdlib Python). Nothing
here is a gate on a merge except the gate suite in pre-commit; the rest is evidence for the overlord's
reading of a report and for the overmind's review.

| What | Command | When | Output |
|---|---|---|---|
| **Gate regression** — every real block, ask and false positive ever recorded, run through the live `guard-bash.sh` | `eval gates` (`GATE_HOOK=<file> GATE_CASES=<file>` to test a staged pair) | pre-commit whenever `agents/hooks/` or the cases change; any time | pass/fail per case (`agents/eval/gates/cases.txt`) |
| **Report score** — shape, attestations that *exercise* vs only *inspect*, verify-with commands that would write or are prose, the security review implied vs obtained, ask count, secret-shaped strings, run metadata, verifier result | `eval report <report.md>` | overlord, after verifying a report | `agents/state/evals/reports/<stem>.json` + flags |
| **Golden defects** — frozen inputs from real misses replayed through the persona that should have caught them, at its own model row | `eval golden [--case id]` (`--persona` overrides the case's persona — a replay through the wrong persona is not a measurement) | overmind review; after any persona edit that claims to fix a miss | `agents/state/evals/golden/<ts>.json`, catch/miss with evidence |
| **Scorecard** — drift by kind per week, gate-suite false positives, dispatch rate and days since the last report, cost per initiative, ask queue age, reports scored, golden catch rate, standing evals (`briefs/80-adopt-work-kit.md` A5) | `eval rollup` | overmind review step 2 | `agents/state/evals/SCORECARD.md` |
| **Token ledger** — one row per (session, agent, day, model) from every local transcript | `usage scan` · `usage report` · `usage session` | every `eval rollup`; any close-out | `agents/state/usage.tsv` (committed) |
| **Cost ledger** — one row per dispatch and per tick on exit (turns, USD, duration, exit subtype, origin) | — | every dispatch, every tick | `agents/state/costs.tsv` (the file the circuit breaker reads) |
| **Activity ledger** — one row per unattended non-read action (§10) | `agents/bin/act` | every fair-game action by a worker, overseer, JOB or the tick | `agents/state/activity.tsv` (committed; the board and the brief read it) |

Rules: a real miss becomes a golden case **before** the persona is edited, and a persona edit that
does not move the catch rate is prose, not a fix. A hook false positive or negative becomes a gate
case in the same commit as the hook change. Eval runs never write drift lines (`AGENT_EVAL=1`).
Estate-specific knobs live in `agents/eval/config.json`; `EVAL_REPO=<path>` scores reports in the same shape in another repo.

## 9. Session lifecycle (added 2026-09-30, overmind with the owner)

Titles (`agents/prompts/session-title.md`): `* ADJ` (was `* LORD` until 2026-10-25; read both until 2026-11-25) / `* MIND` = newest open of that role ·
`JOB` = a one-off job running · `? JOB` = waiting on the owner · `✓ …` = finished, do not reopen.

| Rule | Detail |
|---|---|
| **Close marks ✓** | Every ADJ / MIND / JOB session retitles itself `✓ …` as its last step and clears its star file. |
| **One-offs are JOBs — and only one-offs** | A standalone one-off (initiative `-`) goes to a fresh `JOB` session. Initiative work never goes to a JOB: building → `dispatch`; executing → a `worker` subagent of the attended overlord. |
| **Work lives in state, not sessions** | Anything still owed is a row in `agents/state/overlord.md` (and on the board). |
| **The file is the channel; the message is the pointer** *(2026-10-17)* | A cross-session message carries the ask number, the file path and at most two lines — never the go text, never a command. The go lives in the *Ask the owner* row; the receiver reads the row. (10-05: a `send_message` that merely quoted a go was classifier-denied.) |
| **JOBs talk to their parent, never to the owner** | A JOB's your-hand action or question goes by `send_message` to the starred ADJ (else `star-LORD`), else to the **DESK** (`prompts/desk.md`), which writes the *Ask the owner* row, pushes to the owner's phone and relays his answer. One queue. |
| **Daily sweep** | `agents/prompts/sweep.md`, Sonnet: archive `✓` idle > 12 h; archive anything idle > 3 days except working sessions, recording a *Watching* line first; flag JOBs older than 24 h; log to `state/sweep.log`. |
| **Rotation: carry → successor → ✓ → archive** *(2026-10-17, owner: "the ability for the sessions to clear themselves and restart each other to continue from carry")* | At the H6 notice (150K context, or a resume after ≥55 min idle), at a close-out whose work continues, or on "rotate": write `agents/state/carry/<role>.md` (2–5 KB: in flight with paths, waiting on the owner, done, open-not-urgent, `lost on clear:`), the usage row, commit; **create the successor** with `create_session` (same model and mode, title `* <ROLE> - <what> (cont.)`, prompt `Read agents/prompts/<role>.md … Continue from carry: <path>`); move the star to it; retitle self `✓` and `archive_session` self. The successor reads the carry, runs `agents/bin/rehydrate`, and says in one line what it picked up. A `✓` session with no fresh carry is a `CARRY MISSING` line in `eval rollup`. Procedure: `agents/prompts/rotation.md` (built 2026-10-17). |
| **The weekly hour** *(2026-10-17, owner: Sunday 19:00 America/Chicago; built 2026-10-18)* | The user timer `agent-weekly.timer` (`hosts/node1/systemd/user/`) runs `agents/bin/strategist run weekly` directly (no `tick` hop) — the strategist in `weekly` mode: `state/brief/<date>-weekly.md` (last week's big thing done / moved / untouched; ≤6 closures proposed, "still want this?"; the top 5; the week's one big thing) and **one push on `asks`** (tap = the board). The owner answers in his adjutant session in one phrase (`yes` = every pick) and the overlord runs `apply` (his words verbatim into `## Decided`; the strategist moves the closed rows). First run **2026-10-25** (`agents/state/weekly.json` gates the timer and the alarm). `WEEKLY CHECK-IN DUE` is an alarm in Monday's brief and `rehydrate` until the answer lands. Quarterly the weekly asks **Goals — still yours?** (only the owner edits `goals.md`). |
| **Commit and push (attended)** *(2026-10-25, 80-adjutant)* | Attended sessions share one clone and raced (10-25 18:16: `git pull --rebase` dropped a commit after a dual-remote push had landed it on Forgejo only). The one way: `agents/bin/commit-push <explicit paths> -m …` — status lock (60 s), those paths only, rebase onto `origin`, push, then `origin/main == forgejo/main == main` verified by `ls-remote`; a disagreement is reported (exit 3), never forced |
| **Audit** | The overmind's monthly review reads `sweep.log`, `state/jobs/`, `activity.tsv`. Archiving is reversible. |

## 10. In the loop (added 2026-10-17 — owner: "make sure i'm in the loop of the things going on autonomously")

**Phone first (the owner, 2026-10-17: "my phone should be the center of notifications and reviews, any kind of ad-hoc
non-sit-down-desktop session … realistically I'm going to interact with almost everything primarily through Firefox (or
web app) on android").** Every surface in this section is designed for Firefox on Android at a narrow, non-standard
viewport first and the desktop second: the board, the brief, the report cards, the claude.ai/code session where the
H4-ask prompt is tapped and one-phrase replies are typed. Rules: content fits one column at ~360 CSS px with no
horizontal scroll; no hover-only affordance; tap targets, not links in prose; *your three* and *waiting on you* before
everything else; a report shows as a card (Outcome · Needs the owner · verify count) before its full text; nothing
Chrome-only. The desktop is used only where it is required — the manual-mode sitting, a terminal-only mod. **The
notification light is the vocabulary** (a planned handset, has one; the owner's phone has none):
`asks` = something waits on the owner (light on), `alerts` = something broke (light on), `info` = the brief and
"fixed:" notices (no light); channel light colours are set on the device, the owner's hand, in `docs/phone-notifications.md`.
Quiet by default: alerts and blocking asks push at once; everything else rides the morning brief; never more than five
pushes a day. The device's real screen size and resolution go into `docs/phone-notifications.md` § Devices from the
maker's own page when it ships (verified, never inferred), and the board's narrow breakpoint is re-checked against it.

Every unattended action is findable within two minutes on the board and within a day in the brief. Mechanisms:

| Piece | What it is | Status |
|---|---|---|
| **Activity ledger** | `agents/bin/act <initiative|-> "<what>" --undo "<how>" --proof "<path>"` → `agents/state/activity.tsv` (ts · who · initiative · what · undo · proof). Every fair-game action by a worker, overseer, JOB or the tick writes one; a report whose *What changed* names an action with no `act` row is an `eval report` flag | `act` built 2026-10-17; the flag is `80-in-the-loop`'s |
| **The board — the single pane** (`board.infra.example`, every 2 min from `main`) | the **Autonomous** column (last 24 h of `activity.tsv`: what · who · undo · proof link), the last-tick and plan pills, and since 2026-10-18 the header `now · on deck · week` from `next.md` with its age, **Your three** (the top `priorities.md` row per slot, the rest collapsed), **Arc** (one line per spec with `DEAD` / `STALE` / `ORPHAN` pills), **Threads** (`house` first), the **Weekly** card while an answer is owed. Phone order (one column): your three → asks → weekly → brief → arc → threads. H3-scanned; a malformed file = banner + skip, never a failed render | `80-in-the-loop` + `80-strategist`, live |
| **The morning brief** | ≤40 lines, **no tables**, at `agents/state/brief/<date>-morning.md`, pushed on `info` (tap = the board): bottom line · plan line · alarms line · now / on deck / week · **moved since the last brief** · overnight (with proof) · broke (the senses, verbatim) · would do / did · *your three* by slot · waiting on the world · at most one question | the strategist in `daily` mode inside every tick (`tick.md` step 6) since 2026-10-18; first scheduled 2026-10-19 06:00 |
| **Pushes** | `finish-notice` per dispatch stays. An unattended *fix* (anything beyond a restart) pushes once: "fixed: <what> · undo on the board". Never more than five pushes a day from the framework — **enforced by `agents/bin/push`** (r2, 2026-10-25: a per-day counter in `runs/`; `--channel alerts` exempt; over budget the push is appended to `runs/push-deferred.md` and the next daily brief folds it into *Moved*); the rest waits for the brief. The owner's phone only, delivery verified per target | finish-notice live; the fix push is the tick's (`act` + `push`) |
| **Senses** | `agents/senses.tsv` (source · condition · wake kind) and an HA webhook that fires a one-shot wake into the starred ADJ (else LORD) (the `finish-notice` mechanism) for any alarm the owner wires to it; daily patrols inside the tick (pods not Running/Completed, CronJob health, disk and cache fill, cert expiry, backup freshness, arr queues stuck, Jellyfin/Plex DB health, HA unavailable entities, Photos-app job failures, updates pending, the D18 sentinel checks) | initiative after `80-in-the-loop` (`80-patrols`, week 3) |
| **Mods** (Claude Code plugins) | under `agents/mods/`: **`adjutant-board`** (first named `overlord-board`) — the board as a band above the prompt, drawn per role (Adjutant board in an ADJ session, Overmind board in a MIND one: role rows, subagent states, your three, pipelines, alarms, tick/ran/asks/ceiling/plan/spend) plus a `/board` pane, fed by `board.json` / `agents.json` / `pipelines.json` over the LAN, zero model tokens — the home counterpart of an earlier kit's activity board (2026-10-21, renamed and brought to the earlier mod's functions 2026-10-25; supersedes `underway-board`); `idle-cache-guard` (close out before the 1-hour cache lapses). A mod draws only on the host's own surface (Desktop app, terminal), never on the phone or web client (`80-in-the-loop` researcher, Claude Code docs) — the board page is the surface for Remote Control sessions | `adjutant-board` 16 tests pass under `claude plugin test` 2.1.306 (Desktop-engine run 2026-10-21 on the first version); `CLAUDE_CODE_PLUGIN_DIRS` is the owner's settings line (`agents/mods/README.md`) |
| **The plan line** | `plan 5h X% · 7d Y% · Pro-eq Z% · attended 7d $A (S%)` in the brief and the board header (§6) | `80-rotation-and-plan` |
