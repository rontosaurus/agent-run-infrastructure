# agents/mods — Claude Code mods (plugins with `hooks/register.tsx`)

Attribution: the shape follows an earlier agent-plugin kit: a mod is a directory with `.claude-plugin/plugin.json`, `hooks/hooks.json` naming one module,
and `hooks/register.tsx` exporting `register(on)`; the `claude-code` import supplies `atom`, `read`, `update`, `Register`;
tests use `claude-code/testing` (`mock.env`, `mock.clock`, `$.ui.mount`). `idle-cache-guard` was copied from the kit and
adapted 2026-10-17 (`80-in-the-loop`); `adjutant-board` (first named `overlord-board`) was written here 2026-10-21 (overmind with owner: "an overlord
mod like the adjutant mod") and supersedes the kit-derived `underway-board` (removed the same day; git history has it).

- `adjutant-board/` — **the adjutant's board, the home counterpart of an earlier kit's activity board** (renamed from its first name 2026-10-25, `80-adjutant-mod`; git history has the old path). It **draws per role**, found by matching the session's own id (`$.session.id()`) against `agents.json`: in an `ADJ` / `LORD` session the **Adjutant board**
  (`⠿ ADJUTANT · <topic> · N tasks · ctx NNK/150K · age · today ≈$` + `now ·` sub-line, running subagents with a spinner / `◌ quiet Nm` after 10 idle minutes / `✖ blocked` on an error, the coordinator row — the live `* COORD` tab if there is one, else
  `coordinator · headless · N awaiting a view · last HH:MM` — the strategist row `strategist · <mode> ok|✖ rc N · HH:MM` with `on deck:` / `week:`, **your three**, a pipelines line of text bars, centred alarm rows, and a foot
  `tick · ran · asks · open · ceiling · plan · subagents $ · all $` with a `board` button); in a `MIND` session the **Overmind board** (roles row with state and spend, `gates` and `golden`, `review: last <date> · debriefs since N ·
  drift since: hook-ask · hook-block · classifier-deny · waived`, and `▲ another MIND session is live`); any other session gets one dim line. Rows cut to the band's width keep the uncut text in a **hover card**; an initiative
  id links to its card on the board page (`/#card-<id>`, only for open / waiting / running cards — the page has anchors for exactly those); tracker / PR links, the remote auth auth strip and peer "open it in `<folder>`" rows
  are **not ported** (no tracker, no remote auths, no role folders until `80-coordinator-live`; the code carries the TODO). **One data path** (as decided 10-21): everything is a file `agents/bin/board` renders on node1,
  fetched through the engine (`$.http.fetch`; LAN or WireGuard only): `board.json` every 60 s, `agents.json` and `pipelines.json` every 30 s, plus a refetch after a turn. board.json gained `review` and `alarms.recent_denies`
  for this mod (counts and dates only, H3-scanned; `gates` stays null until something writes `agents/state/evals/gates.last`) and may later carry `topics` (`80-work-alignment` M3: coloured ■ before rows). If `agents.json`
  is unreachable the role is unknowable and the Adjutant board is drawn without its own row. `/board` opens a pane with every priority, the threads waiting on the owner, every Ask the owner card, an **Agents (24 h)** list, the
  autonomous actions of the last 24 h, the brief and spend. Zero model tokens; reads the board, writes nothing. `ADJUTANT_BOARD_URL` in the environment overrides the board.json URL (the two siblings are derived from it).
  r2 (2026-10-26): every area is a headed block (`── Agents`, `Your three`, `Pipelines · RomM`, `Alarms`); the band collapses blocks to heading + first lines when short; the pane draws Pipelines with a sub-heading per item.
  Tests: `hooks/register.test.tsx` (21, pass 2026-10-26 under Claude Code 2.1.306 with `claude plugin test`).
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
phone's view is the board page.** *(2026-10-25: for any Remote Control session the floating `https://board.infra.example/band` page supersedes the mod — `docs/work-board.md` §`/band`.)* *(2026-10-25 `80-band-adjutant`: the page now copies this mod's look and header — `ADJUTANT · ctx NK/150K · age` — and `80-adjutant-mod` then brought the mod itself to the same wording and the earlier mod's functions; it stays uninstalled on node1 until the install line below.)*

## Checking a mod

node1's `claude` (2.1.306) has both subcommands, so there run `claude plugin validate agents/mods/adjutant-board && claude plugin test agents/mods/adjutant-board`. The Desktop app ships its own engine (2.1.304 on 2026-10-21, at `%APPDATA%\Claude\claude-code\<ver>\<hash>\claude.exe`,
`$CLAUDE_CODE_EXECPATH` inside a Desktop session); the `claude` on PATH on DESKTOP (2.1.241) has neither subcommand:

```bash
"$CLAUDE_CODE_EXECPATH" plugin validate agents/mods/adjutant-board && "$CLAUDE_CODE_EXECPATH" plugin test agents/mods/adjutant-board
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
  "CLAUDE_CODE_PLUGIN_DIRS": "/home/agent/framework/agents/mods/adjutant-board:/home/agent/framework/agents/mods/idle-cache-guard"
}
```

On DESKTOP the same key with `D:\home\user\Claude\Code\Projects\infra\agents\mods\adjutant-board` (the Windows
clone; `git pull` it now and then — the mod itself reads nothing from the clone, only the live board). Keep any `env`
keys already there. Start a new session; nothing needs restarting on the host. A Desktop session that wrote the mod
through the plugin-authoring skill hot-loads it for that session only; the settings line is what makes it permanent.

Off-switch: remove the env key. If a mod fails to load, a `claude -p` run shows it on stderr and an interactive
`--plugin-dir` session shows a dim transcript line; otherwise `claude --debug` (`hooks module <name> not loaded: <reason>`).

Spike proof (2026-10-17, `80-in-the-loop`): a throwaway `claude -p` on node1 with two directories in
`CLAUDE_CODE_PLUGIN_DIRS` listed both in the init message's `plugins` array (`"source":"<name>@inline"`), emitted the
guard's `{"type":"system","subtype":"ui_status","plugin":"idle-cache-guard"}` event (its `prompt.submit` hook ran), and
wrote nothing to stderr.
