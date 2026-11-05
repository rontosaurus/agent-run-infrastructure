# agents/ — the agent framework (spec 80)

**Spec:** [`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md) ·
**tables every role reads:** [`ROUTING.md`](ROUTING.md)

```
personas/   Claude Code subagent definitions (model + tools per role) — symlinked to ~/.claude/agents
prompts/    adjutant (/adjutant; /overlord is the alias until 2026-11-25; prompts/overlord.md is a pointer) · coordinator (live session + headless section read by `bin/coordinate`) · overseer system prompt (dispatch) · overmind (/overmind) · job · sweep · desk · session-title · tick · strategist (read as a file: daily/attended/weekly/apply)
hooks/      class-H gates: guard-bash.sh (H1 H2 H4), session-start/end (H5 registry), context-watch.sh (H6), git/pre-commit (H3)
bin/        dispatch · merge · finish-notice · sessions · drift · note-to-overmind · pulse · install · eval · ceiling · verify · usage · board · push · tick · strategist (arc · lint · alarms)
eval/       gate regression cases (gates/cases.txt) · golden defects (frozen inputs + case.json) · config.json (estate knobs) · prices.json
state/      overlord.md · notes-to-overmind.md · drift.log · briefs/ · reports/ · jobs/ · evals/ · archive/ · costs.tsv · usage.tsv · plan-usage.tsv · ceiling.json · sweep.log (committed)  sessions/ runs/ scratch/ (runtime)
```

## Running it

| You want | Do |
|---|---|
| act as the adjutant | open a session on node1, `/adjutant` (or `/overlord`, alias until 2026-11-25) |
| get facts without spending the adjutant's context | write `agents/state/asks/<date>-<n>-<slug>.md`, `agents/bin/coordinate --wait 90 <ask>` — read-only Sonnet appends a `## View`; `coordinate --probe` re-runs the permission controls |
| commit + push from an attended session | `agents/bin/commit-push <paths> -m "…"` — locked, explicit paths, rebase, push, verifies origin == forgejo == local |
| hand the coordinator a job (adjutant) | `agents/bin/handoff` — numbers `agents/state/handoffs/<date>-<n>-<slug>.md`, writes the front matter, sends `handoff ready: <path>` to `star-COORD` (or says none is live); a dispatch needs an *open, committed* handoff |
| group the day's work by topic | `agents/bin/topics open\|close\|list\|lock\|unlock\|tag\|heading` — squares 🟦🟥🟨🟩🟪🟧, ≤3 live topics (`state/sessions/topics.tsv`); a topic's colour is remembered (`state/sessions/topic-colours.tsv`) and reused when no live topic holds it, else a free one is taken quietly; two topics share a colour only in `heading` for a remembered closed topic, and in the map past six names; `topics heading <name\|id> [update\|proposal\|ending]` prints the adjutant's heading line (🟢 / 🔺🟢 / 🛑🟢; exit 1 for a name in neither register nor map: `topics open` first; the coordinator's argv table is unchanged); held news in `state/sessions/held/<topic>.md`, drained by `digest?` |
| create or edit a row in `overlord.md` | `agents/bin/row` — lock, one edit, `commit-push`, unlock (the coordinator's only way to touch the file) |
| role guard (scopes the live coordinator) | `agents/hooks/role-guard.py` (PreToolUse + UserPromptSubmit); `agents/lib/role.sh role\|sid` resolves a caller's role; cases `agents/eval/roles/cases.jsonl`, run by `agents/bin/eval role-gates`; role files `~/.local/state/infra-role-guard/roles/<cli sid>` (outside the repo since 2026-10-26); PreToolUse matcher `Edit\|Write\|MultiEdit\|Bash\|Agent\|SendMessage\|AskUserQuestion\|…\|Read\|Grep\|Glob\|WebFetch\|WebSearch\|mcp__.*` |
| the coordinator's folder | `hosts/node1/roles/coordinator/` → `~/sessions/roles/coordinator/` (`agents/bin/install`): `CLAUDE.md`, `.claude/settings.json` (`agent`), `.claude/agents/coordinator-tab.md` (narrow `tools:`) |
| see what keeps coming up in the framework's own logs | `agents/bin/pulse` — stdlib, no model, read-only over `drift.log`, notes after the last review marker, debrief items 2 and 4, report *Drift / friction*; writes `agents/state/pulse.md` (14 days ranked by count, new since the previous pulse, an empty *Suggested fixes* for the overmind); last line `nudge: yes\|no` (a pattern newly at 3+). Short section on the board. Hook-ask/block H4 lines are not ranked unless `--all`. `agents/bin/pulse-nudge` + `hosts/node1/systemd/user/pulse-nudge.{service,timer}` (Sun 18:30, tier 3; staged, not enabled) send one counts-only `notify` to the owner's phone on `nudge: yes`; `--stdout` to look |
| how the adjutant writes to the owner | `agents/prompts/adjutant-messages.md` — `·` for no news, source icon + status word, one big thing, "Also in flight", flags to `note-to-overmind` |
| keep the day's coordinator and strategist seats open (adjutant) | `agents/bin/seats status [--json]` — read-only; per seat `open · sid · claimed · model`, or `ABSENT` / `DEAD` / `WRONG MODEL` with the exact `create_session` arguments, or `PENDING (ticket issued HH:MM) — wait` while a created child has not claimed or starred yet (never open a second one); exit 0 both open, 1 a seat needs opening, 2 only PENDING. The adjutant runs it at every wake and turn one and opens what is missing (not on the coordinator's argv table) |
| review the framework | `/overmind` (with the owner) |
| start an initiative | overlord: write a brief, `agents/bin/dispatch 40-bazarr-repoint brief.md [--model opus]` |
| see what is running | `agents/bin/sessions`; `tail -f agents/state/runs/<id>-*.log` (text) — `.jsonl` beside it is the raw stream; cost lands in `state/costs.tsv` on exit |
| finish an initiative | overlord verifies attestations + gates, `agents/bin/merge <id>`, checks the spec Log, pushes |
| (re)install hooks/symlinks after a pull | `agents/bin/install` |
| score a report / check the hooks | `agents/bin/eval report <file>` · `agents/bin/eval gates` (ROUTING §8) |
| check the daily circuit breaker | `agents/bin/ceiling` (reads `state/ceiling.json` + today's `costs.tsv`, actual + reserved shown apart; exit 1 = spent; unattended `dispatch` runs `ceiling --reserve <budget>` and appends a `reserved` row under `flock costs.tsv` — zero overshoot, settled at run exit, kept if the run dies with no result (F5/F7, 2026-10-29); interactive warns) |
| record a report's verification | `agents/bin/verify <report.md> [--wt <worktree>]` — reruns each read-only Verify-with row, writes `state/evals/reports/<stem>.verify.md` (PASS/FAIL/CHECK/REFUSED/SKIP); the overlord resolves CHECK rows and annotates environmental FAILs by hand |
| see token use and cost by role / persona / model / initiative | `agents/bin/usage scan && agents/bin/usage report` — list-price cost is an API-equivalent measure of work, not money billed on a subscription; prices in `agents/eval/prices.json` (add a dated entry when prices change, never edit an old one) |
| send the owner a phone push (his the owner's phone only; target hard-coded) | `agents/bin/notify [--channel asks\|alerts\|info] "<title>" "<message>" [<https url>]` — `--dry-run` prints the body without the token | (`agents/bin/push` is a deprecated shim for it)
| the strategist (where the hour goes): files, modes, alarms | `agents/prompts/strategist.md`; state `agents/state/{arc,priorities,next,threads}.md`; `agents/bin/strategist arc\|lint\|alarms`; the weekly hour is `agents/bin/tick weekly` from the user timer `agent-weekly.timer` (Sun 19:00 CT; first run 2026-10-25, guarded by `agents/state/weekly.json`) |
| render the agent board | `agents/bin/board` — a user timer renders it every 2 min to `/opt/board/www` (`docs/work-board.md`) |
| tell the owner + the starred ADJ (else LORD) that an overseer exited | `agents/bin/finish-notice <id>` — `dispatch` runs it on exit; `--dry-run` to test |
| measure the framework itself | `agents/bin/eval rollup` → `state/evals/SCORECARD.md` · `agents/bin/eval golden` (cents; replays real misses through the personas) |

**Merge runs the formal-verification checks (80-fv-merge-gate, 2026-10-29; design-review APPROVE WITH CHANGES).** In `merge`'s green phase — after verify, before the fast-forward, for every caller, in the branch worktree — a diff touching a file in `agents/fv/triggers.txt` (the traceability table's sources: star, rotate, dispatch, ceiling, row, status-lock, commit-push, strategist, tick, `lib/ledger.sh`, the three prompts, `agents/fv/*.tla|*.cfg`; main's copy of the list is the one used) runs `eval tla` (`fv: tla PASS (model; code cites unverified) N configs Ns`); a diff touching `agents/hooks/**` or `agents/fv/{gen,oracle,fvlib,podexec}.py`/`oracle.sh` runs the guard oracle in regression mode (`eval guard-oracle --regress`: 4 roles × the 73-command corpus + 70 generated per role, fixed seed 20261029, against the committed `agents/fv/baseline.json`; `fv: oracle PASS 0 new / 2 fixed`, `fixed:` lines are information). A defect refuses; a missing toolchain, a down pod or a 10-minute timeout refuses with a distinct reason and the exact command `merge <id> --waive-fv "<why>"`. `--waive-fv` merges and writes one `waived-fv` drift line; a coordinator is hard-refused it (and a coordinator's failure "goes up"). A branch touching neither path runs neither check. The baseline is regenerated by `agents/fv/oracle.sh regress --write-baseline` as its own commit. Host dependencies (`~/opt/tla`, `~/opt/fv-venv`) are listed in the header of `agents/bin/install`.

**Wiring the role guard (the owner's hand, one command: `agents/bin/install --wire-role-guard`).** The guard binds only once it is in `~/.claude/settings.json`; the block is `agents/hooks/settings.role-guard.json`. A plain `agents/bin/install` copies the guard files but never wires them. `--wire-role-guard` runs `eval role-gates` first, copies the guard, keeps a dated `settings.json.bak-*`, replaces any older role-guard-wrapper hook with the current command and appends the block (de-duplicated by command, other entries kept). Both hook commands fail closed: if `~/.claude/hooks/role-guard-wrapper.sh` is missing they read the payload and DENY (PreToolUse) / BLOCK (UserPromptSubmit) when its `cwd` is under `~/sessions/roles/`, and exit 0 for any other cwd. `install --check` prints `role-guard: wired` or `role-guard: not wired` and does not fail for not-wired; `install --wire-role-guard --check` fails while it is not wired. Until a probe session's first prompt shows `[role-guard] role=coordinator`, the adjutant does not open a live coordinator and the headless `agents/bin/coordinate` serves (the adjutant dispatches, verifies, merges and creates rows as before).

**The coordinator's `agents/bin` argv table (read 6, 2026-10-26; mirrors `ARGV` in `agents/hooks/role-guard.py`, checked by `test_role_guard`).** Every allowed tool's WHOLE argv must match one shape; anything else is denied. `<id>` initiative id (`<idd>` or `-`), `<n>` integer, `<text>` one argument not starting with `-`, `<report>`/`<brief>`/`<handoff>`/`<carry>` a `.md` directly under `agents/state/{reports,briefs,handoffs,carry}/`, `<wt>` `~/framework-wt/<id>`, `<repo>` the repo, `<state>` a path in the coordinator's write scope; `+` one or more, `[..]` optional in order. Not on the table, so denied: `status-lock` (runs anything), `handoff` (the adjutant's). A coordinator's subagents never run `dispatch`, `merge`, `status-lock`, `board`, `star`, `handoff` (by path, through an interpreter, a wrapper or `xargs`); its read-only subagents run `kread`/`langet` only.

| tool | the whole argv must be one of |
|---|---|
| `rehydrate` | `rehydrate` |
| `sessions` | `sessions` |
| `board` | `board --band` |
| `usage` | `usage report` · `usage session` · `usage plan` |
| `ceiling` | `ceiling [--live] [--json]` |
| `kread` | `kread get\|describe\|logs <kword> [<kword>] [-n <kword>] [-A] [-l <sel>] [--wide] [--tail <n>]` |
| `langet` | `langet <url>` |
| `verify` | `verify <report> --wt <wt>` |
| `merge` | `merge <id> --handoff <handoff>` |
| `dispatch` | `dispatch <id> <brief> --handoff <handoff> [--model sonnet\|opus] [--turns <n>] [--budget <n>]` |
| `topics` | `topics list` · `topics open <text> [<id>+] [--force]` · `topics close\|lock\|unlock\|digest <text>` · `topics tag <id>` · `topics hold <text> <text> <text>` |
| `row` | `row add-initiative <id> <text> <text> sonnet\|opus <text> <text>` · `row add-ask <n> <id> <text> <text>` · `row append <id> <text>` |
| `star` | `star COORD <sid> <text>` · `star --clear COORD` |
| `act` | `act <idd> <text> [--undo <text>] [--proof <text>]` |
| `drift` | `drift <kword> <idd> <text>` |
| `note-to-overmind` | `note-to-overmind <text>` |
| `commit-push` | `commit-push [-C <repo>] -m <text> <state>+` · `commit-push [-C <repo>] <state>+ -m <text>` |
| `finish-notice` | `finish-notice <id> --dry-run` |
| `strategist` | `strategist run reconcile --debounce 30 --detach [--origin attended]` · `strategist drift` · `strategist alarms` |
| `push` | `push --channel asks [--dry-run] <text> <text>` |
| `rotate` | `rotate check <carry>` |
| `eval` | `eval role-gates` |
| `install` | `install --check` |

Overseers run `claude -p --dangerously-skip-permissions` in their own git worktree
(`~/framework-wt/<id>`, branch `init/<id>`). **The hooks are the guardrails** for those runs:
H4 makes every A2 (irreversible) command shape fail, and the overseer prompt tells it to stage such
actions for the owner instead. Hooks are installed user-wide (`~/.claude/settings.json`) so they also
bind interactive sessions.

## Changing it

The framework's *rules* are the overmind's: persona text, model rows, gate triggers, budgets and the rules in
the prompts change in an `/overmind` session with the owner and get a spec 80 Log line. Tooling under `bin/`,
prompt wording and state files may be fixed by an initiative or an attended overlord — flag `framework` in the
report or commit so the next review logs it (narrowed 2026-10-05, review 7). Everything else goes to
`state/notes-to-overmind.md`.
