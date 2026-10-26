# agents/ — the agent framework (spec 80)

**Spec:** [`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md) ·
**tables every role reads:** [`ROUTING.md`](ROUTING.md)

```
personas/   Claude Code subagent definitions (model + tools per role) — symlinked to ~/.claude/agents
prompts/    adjutant (/adjutant; /overlord is the alias until 2026-11-25; prompts/overlord.md is a pointer) · coordinator (read by `bin/coordinate`) · overseer system prompt (dispatch) · overmind (/overmind) · job · sweep · desk · session-title · tick · strategist (read as a file: daily/attended/weekly/apply)
hooks/      class-H gates: guard-bash.sh (H1 H2 H4), session-start/end (H5 registry), context-watch.sh (H6), git/pre-commit (H3)
bin/        dispatch · merge · finish-notice · sessions · drift · note-to-overmind · install · eval · ceiling · verify · usage · board · push · tick · strategist (arc · lint · alarms)
eval/       gate regression cases (gates/cases.txt) · golden defects (frozen inputs + case.json) · config.json (estate knobs) · prices.json
state/      overlord.md · notes-to-overmind.md · drift.log · briefs/ · reports/ · jobs/ · evals/ · archive/ · costs.tsv · usage.tsv · plan-usage.tsv · ceiling.json · sweep.log (committed)  sessions/ runs/ scratch/ (runtime)
```

## Running it

| You want | Do |
|---|---|
| act as the adjutant | open a session on node1, `/adjutant` (or `/overlord`, alias until 2026-11-25) |
| get facts without spending the adjutant's context | write `agents/state/asks/<date>-<n>-<slug>.md`, `agents/bin/coordinate --wait 90 <ask>` — read-only Sonnet appends a `## View`; `coordinate --probe` re-runs the permission controls |
| commit + push from an attended session | `agents/bin/commit-push <paths> -m "…"` — locked, explicit paths, rebase, push, verifies origin == forgejo == local |
| review the framework | `/overmind` (with the owner) |
| start an initiative | overlord: write a brief, `agents/bin/dispatch 40-bazarr-repoint brief.md [--model opus]` |
| see what is running | `agents/bin/sessions`; `tail -f agents/state/runs/<id>-*.log` (text) — `.jsonl` beside it is the raw stream; cost lands in `state/costs.tsv` on exit |
| finish an initiative | overlord verifies attestations + gates, `agents/bin/merge <id>`, checks the spec Log, pushes |
| (re)install hooks/symlinks after a pull | `agents/bin/install` |
| score a report / check the hooks | `agents/bin/eval report <file>` · `agents/bin/eval gates` (ROUTING §8) |
| check the daily circuit breaker | `agents/bin/ceiling` (reads `state/ceiling.json` + today's `costs.tsv`; exit 1 = spent; unattended `dispatch` refuses, interactive warns) |
| record a report's verification | `agents/bin/verify <report.md> [--wt <worktree>]` — reruns each read-only Verify-with row, writes `state/evals/reports/<stem>.verify.md` (PASS/FAIL/CHECK/REFUSED/SKIP); the overlord resolves CHECK rows and annotates environmental FAILs by hand |
| see token use and cost by role / persona / model / initiative | `agents/bin/usage scan && agents/bin/usage report` — list-price cost is an API-equivalent measure of work, not money billed on a subscription; prices in `agents/eval/prices.json` (add a dated entry when prices change, never edit an old one) |
| send the owner a phone push (his the owner's phone only; target hard-coded) | `agents/bin/push [--channel asks\|alerts\|info] "<title>" "<message>" [<https url>]` — `--dry-run` prints the body without the token |
| the strategist (where the hour goes): files, modes, alarms | `agents/prompts/strategist.md`; state `agents/state/{arc,priorities,next,threads}.md`; `agents/bin/strategist arc\|lint\|alarms`; the weekly hour is `agents/bin/tick weekly` from the user timer `agent-weekly.timer` (Sun 19:00 CT; first run 2026-10-25, guarded by `agents/state/weekly.json`) |
| render the agent board | `agents/bin/board` — a user timer renders it every 2 min to `/opt/board/www` (`docs/work-board.md`) |
| tell the owner + the starred ADJ (else LORD) that an overseer exited | `agents/bin/finish-notice <id>` — `dispatch` runs it on exit; `--dry-run` to test |
| measure the framework itself | `agents/bin/eval rollup` → `state/evals/SCORECARD.md` · `agents/bin/eval golden` (cents; replays real misses through the personas) |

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
