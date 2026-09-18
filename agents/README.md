# agents/ — the agent framework (spec 80)

**Spec:** [`roadmap/specs/80-agent-framework.md`](../roadmap/specs/80-agent-framework.md) ·
**tables every role reads:** [`ROUTING.md`](ROUTING.md)

```
personas/   Claude Code subagent definitions (model + tools per role) — symlinked to ~/.claude/agents
prompts/    overlord procedure (/overlord), overseer system prompt (dispatch), overmind procedure (/overmind)
hooks/      class-H gates: guard-bash.sh (H1 H2 H4), session-start/end (H5 registry), git/pre-commit (H3)
bin/        dispatch · merge · sessions · drift · note-to-overmind · install
state/      overlord.md · notes-to-overmind.md · drift.log · reports/ (committed)  sessions/ runs/ (runtime)
```

## Running it

| You want | Do |
|---|---|
| act as the overlord | open a session on node1, `/overlord` |
| review the framework | `/overmind` (with the owner) |
| start an initiative | overlord: write a brief, `agents/bin/dispatch 40-bazarr-repoint brief.md [--model opus]` |
| see what is running | `agents/bin/sessions`; `tail -f agents/state/runs/<id>-*.log` |
| finish an initiative | overlord verifies attestations + gates, `agents/bin/merge <id>`, checks the spec Log, pushes |
| (re)install hooks/symlinks after a pull | `agents/bin/install` |

Overseers run `claude -p --dangerously-skip-permissions` in their own git worktree
(`~/framework-wt/<id>`, branch `init/<id>`). **The hooks are the guardrails** for those runs:
H4 makes every A2 (irreversible) command shape fail, and the overseer prompt tells it to stage such
actions for the owner instead. Hooks are installed user-wide (`~/.claude/settings.json`) so they also
bind interactive sessions.

## Changing it

The framework is the overmind's. Persona text, model rows, gate triggers and budgets change in an
`/overmind` session with the owner and get a spec 80 Log line. Everyone else appends to
`state/notes-to-overmind.md` and leaves the files alone.
