# agents/mods — Claude Code mods (plugins with `hooks/register.tsx`)

Attribution: the shape follows an earlier agent-plugin kit: a mod is a directory with `.claude-plugin/plugin.json`, `hooks/hooks.json` naming one module,
and `hooks/register.tsx` exporting `register(on)`; the `claude-code` import supplies `atom`, `read`, `update`, `Register`;
tests use `claude-code/testing` (`mock.env`, `mock.clock`, `$.ui.mount`). `idle-cache-guard` was copied from the kit and
adapted 2026-10-17 (`80-in-the-loop`); `overlord-board` was written here 2026-10-21 (overmind with owner: "an overlord
mod like the adjutant mod") and supersedes the kit-derived `underway-board` (removed the same day; git history has it).

- `overlord-board/` — **the overlord's board, the home counterpart of the earlier kit's Adjutant board.** Every 60 s (and
  after each turn) it fetches `https://board.infra.example/board.json` through the engine (`$.http.fetch`; LAN or
  WireGuard only — away from home the band is simply empty), distils it to a few hundred bytes of session state and draws
  above the prompt: `OVERLORD · now · <next.md> · ctx NNK/150K · <session age>` (150K = H6's rotation point), `on deck ·
  week`, **your three** (slot-coloured `priorities.md` rows), alarm rows (`✖ board stale` when the 2-minute render is more
  than 10 min old; `▲` for `overlord.md` rows the board could not parse, WIP over 5 initiatives / 4 asks, arc `DEAD` /
  `STALE` pills, `next.md` older than 36 h) and a foot `tick · ran · asks · open · ceiling · plan` with a `board` button.
  `/board` opens a pane with every priority and its next step, the threads waiting on the owner, every Ask the owner card, the
  autonomous actions of the last 24 h, the morning brief's head and spend. Zero model tokens; it reads the board and
  writes nothing. All parsing of the state files stays in `agents/bin/board` (tested in `agents/tests/board`); the mod
  only distils the JSON. `OVERLORD_BOARD_URL` in the environment overrides the URL. Tests: `hooks/register.test.tsx`
  (5, pass 2026-10-21 under Claude Code 2.1.304).
- `idle-cache-guard/` — warns at 45 min idle and at 50 min submits a close-out prompt (or a keep-alive while a
  background task will wake the session), before the 1-hour prompt cache lapses. Adapted from the kit: the macOS
  `osascript` line is dropped (no replacement), and the close-out text says: commit, update the spec Status/Log, name
  what is in flight, stop. Note it **submits prompts on its own** into an idle attended session.

## Where a band is drawn — NOT in a Remote Control client

Claude Code's own docs (`https://code.claude.com/docs/en/plugins/mods/overview`, "Where mods run"): *"Drawing is narrower:
what a mod draws appears in the terminal, the Desktop app, and the VS Code extension."* and the table row *"Remote
Control from claude.ai or the mobile app | Yes, in the session on your machine | In the terminal on your machine"* — the
mod's hooks run, but what it draws appears only on the host's own surface, not on the phone / claude.ai/code. `claude -p`
runs hooks and draws nothing. So the band serves the Desktop app on DESKTOP and a node1 terminal (`cs` tmux); **the
phone's view is the board page.**

## Checking a mod

The Desktop app ships its own engine (2.1.304 on 2026-10-21, at `%APPDATA%\Claude\claude-code\<ver>\<hash>\claude.exe`,
`$CLAUDE_CODE_EXECPATH` inside a Desktop session); the `claude` on PATH on DESKTOP (2.1.241) has neither subcommand:

```bash
"$CLAUDE_CODE_EXECPATH" plugin validate agents/mods/overlord-board && "$CLAUDE_CODE_EXECPATH" plugin test agents/mods/overlord-board
```

`validate` prints what the module hooks, calls, reads and writes (compare it with the comment at the top of the module);
`test` runs `*.test.tsx` in an environment like the one the hooks run in. On node1 the same two commands work once its
`claude` is ≥ 2.1.3xx. A tree the engine refuses (an element a surface lacks, a prop it does not take) is logged as
`<plugin>: ui.render (<Component>) refused: <reason>; the engine drew its own` — in the transcript while a session
hot-reloads the folder, otherwise in `claude --debug`.

## Install (the owner's hand — `~/.claude/settings.json` is a gate file)

Add to the `env` block of `~/.claude/settings.json` (absolute paths; `:`-separated on node1, `;` on Windows):

```json
"env": {
  "CLAUDE_CODE_PLUGIN_DIRS": "/home/agent/framework/agents/mods/overlord-board:/home/agent/framework/agents/mods/idle-cache-guard"
}
```

On DESKTOP the same key with `D:\home\user\Claude\Code\Projects\infra\agents\mods\overlord-board` (the Windows
clone; `git pull` it now and then — the mod itself reads nothing from the clone, only the live board). Keep any `env`
keys already there. Start a new session; nothing needs restarting on the host. A Desktop session that wrote the mod
through the plugin-authoring skill hot-loads it for that session only; the settings line is what makes it permanent.

Off-switch: remove the env key. If a mod fails to load, a `claude -p` run shows it on stderr and an interactive
`--plugin-dir` session shows a dim transcript line; otherwise `claude --debug` (`hooks module <name> not loaded: <reason>`).

Spike proof (2026-10-17, `80-in-the-loop`): a throwaway `claude -p` on node1 with two directories in
`CLAUDE_CODE_PLUGIN_DIRS` listed both in the init message's `plugins` array (`"source":"<name>@inline"`), emitted the
guard's `{"type":"system","subtype":"ui_status","plugin":"idle-cache-guard"}` event (its `prompt.submit` hook ran), and
wrote nothing to stderr.
