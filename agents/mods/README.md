# agents/mods — Claude Code mods (plugins with `hooks/register.ts`), copied from the earlier kit 2026-10-17

attribution: `\\nas2\git\overlord\overlord-cleaned/framework/mods/` (the owner's own earlier framework, cleaned kit
2026-10-16.5). Copied verbatim, then adapted 2026-10-17 by `80-in-the-loop` (below); nothing here is wired until the owner installs it. ROUTING §10: a spike inside `80-in-the-loop` installs them
on node1 (`env.CLAUDE_CODE_PLUGIN_DIRS` in `~/.claude/settings.json` — the owner's line, add it in the sitting if the
spike says yes) and reports whether a mod band renders in a Remote Control session.

- `underway-board/` — an above-prompt band (`ui.render AbovePrompt`): every 5 s runs `agents/bin/board --band` and draws
  its four lines (`now · …`, `asks · n`, `ran · n`, `tick · …`); the label of each line links to
  `https://board.infra.example`. Adapted: the tracker/GitHub link mapping, spinner, columns and hover cards are gone; it
  reads `$INFRA_DIR` (default `~/framework`) and writes nothing. Its test file was rewritten to match and has **not
  been run** (no `claude-code/testing` runner on this host).
- `idle-cache-guard/` — warns at 45 min idle and at 50 min submits a close-out prompt (or a keep-alive while a
  background task will wake the session), before the 1-hour prompt cache lapses. Adapted: the macOS `osascript` line is
  dropped (no replacement), and the close-out text no longer points at the earlier framework's skills/paths (it now says:
  commit, update the spec Status/Log, name what is in flight, stop).

A mod is activated by listing its directory in `CLAUDE_CODE_PLUGIN_DIRS` (colon-separated); the `claude-code` import
supplies `atom`, `read`, `update`, `Register`. Tests use `claude-code/testing` (`mock.env`, `mock.clock`).

## Where a band is drawn — CONFIRMED NOT in a Remote Control client

Claude Code's own docs (`https://code.claude.com/docs/en/plugins/mods/overview`, "Where mods run"): *"Drawing is narrower:
what a mod draws appears in the terminal, the Desktop app, and the VS Code extension."* and the table row *"Remote
Control from claude.ai or the mobile app | Yes, in the session on your machine | In the terminal on your machine"* — the
mod's hooks run, but what it draws appears **only in the terminal on node1**, not on the phone / claude.ai/code. The
reference table lists `AbovePrompt` as *"Terminal, Desktop"*. `claude -p` runs hooks and draws nothing. So the band helps
when the owner is at a node1 terminal (`cs` tmux); **the phone's view of the same four lines is the board page.**

## Install (the owner's hand — `~/.claude/settings.json` is a gate file)

Add to the `env` block of `~/.claude/settings.json` (absolute paths, colon-separated; `;` on Windows only):

```json
"env": {
  "CLAUDE_CODE_PLUGIN_DIRS": "/home/agent/framework/agents/mods/underway-board:/home/agent/framework/agents/mods/idle-cache-guard"
}
```

(Keep any `env` keys already there; this assumes the branch is merged so the paths exist on `main`'s clone.) Start a new
terminal session; nothing needs restarting on the host. Once on:

- **underway-board** — four dim-labelled lines above the prompt box in every terminal session: what is *now*
  (`agents/state/next.md`), how many *asks* are open (`overlord.md`), how many autonomous actions *ran* in the last 24 h
  (`activity.tsv`), and when the governor last *ticked* (`runs/tick.json`). Zero model tokens. Absent in remote clients.
- **idle-cache-guard** — after a turn ends, a toast + status line at 45 min idle; at 50 min it submits a close-out prompt
  (or, while a background task or session cron will wake the session, up to three one-word keep-alive prompts) so the
  1-hour prompt cache is not rewritten cold. Note it **submits prompts on its own** into an idle attended session.

Off-switch: remove the env key. If a mod fails to load, a `claude -p` run shows it on stderr and an interactive
`--plugin-dir` session shows a dim transcript line; otherwise `claude --debug`
(`hooks module <name> not loaded: <reason>`).

Spike proof (2026-10-17, `80-in-the-loop`): a throwaway `claude -p` with both directories in `CLAUDE_CODE_PLUGIN_DIRS`
listed both in the init message's `plugins` array (`"source":"underway-board@inline"`, `"source":"idle-cache-guard@inline"`),
emitted the guard's `{"type":"system","subtype":"ui_status","plugin":"idle-cache-guard"}` event (its `prompt.submit` hook
ran), and wrote nothing to stderr.
