# agents/mods — Claude Code mods (plugins with `hooks/register.tsx`)

Attribution: the shape follows an earlier agent-plugin kit: a mod is a directory with `.claude-plugin/plugin.json`, `hooks/hooks.json` naming one module,
and `hooks/register.tsx` exporting `register(on)`; the `claude-code` import supplies `atom`, `read`, `update`, `Register`;
tests use `claude-code/testing` (`mock.env`, `mock.clock`, `$.ui.mount`). `idle-cache-guard` was copied from the kit and
adapted 2026-10-17 (`80-in-the-loop`); `adjutant-board` (first named `overlord-board`) was written here 2026-10-21 (overmind with owner: "an overlord
mod like the adjutant mod") and supersedes the kit-derived `underway-board` (removed the same day; git history has it).

- `adjutant-board/` — **the adjutant's board, the home counterpart of an earlier kit's activity board** (renamed from its first name 2026-10-25, `80-adjutant-mod`; git history has the old path). It **draws per role**, found by matching the session's own id (`$.session.id()`) against `agents.json`: in an `ADJ` / `LORD` session the **Adjutant board**, in this order (0.3.0, `80-review13`):
  **your three** (`<#> <slot> · <next (who)>` — the column that says what to do; the hover card keeps the whole row, `what` included), then the **three role lines, always drawn and never cut by the row budget**:
  `ADJUTANT · <topic> · N tasks · ctx NNK/150K · age` (the `now ·` text folded into the same line under 12 rows, its own line from 12), `coordinator · <busy|idle Nm|closed|absent> · <topic> · N tasks · NNK · age`
  (`absent · open it on the first handoff` when no COORD row exists at all) and `strategist · <state> · <mode> ok|✖ rc N · last HH:MM · on deck: …`; then the **alarms** — one line `▲ N alarms: <first words of each>` under 12 rows (the hover card
  holds the rows whole), the full rows under an `Alarms` heading from 12 — and a **foot** `asks N · open N · today ≈$ · tick HH:MM` with a `board` button. From 12 rows the band also draws heading rules (`── Your three`, `── Agents`; all or none),
  and, as room allows, running subagents (`⠿` working / `◌ quiet Nm` after 10 idle minutes / `✖ blocked` on an error). **Pipelines are on the `/board` pane**; the band draws one row per group (`▲ RomM · N warn · Conversion …`) only when a
  pipeline row is warn-toned or an item is unavailable, and it is the first thing to give way when rows are short. When rows run short the order of give-way is: that pipeline row, the heading rules, the subagent lines, the separate `now ·` line;
  the three role lines, the alarms line and the foot stay, and below six body rows your three go from the bottom. **Which row stands for a role:** `agents.json` spells the roles `COORD` / `STRAT` (`COORDINATOR` / `STRATEGIST` are accepted too) and
  marks titles `* ` (live) or `✓ ` (closed, ROUTING §9) — busy beats idle, a `* ` title beats an unmarked one, then the most recently active; a closed row is never picked while a live one exists (state `closed` when only `✓` rows exist, `absent`
  when none) and **never counts in a sum or in the "another MIND" alarm**. In a `MIND` session the **Overmind board** (`OVERMIND · <topic> · N tasks · ctx · age`; its own running subagents under that line, as on the adjutant band, giving way after the review counters; a roles row `adjutant <state> $ · coordinator <state> $ · strategist <state> $` from the same selection;
  `golden c/t at HH:MM` — `gates …` only when something has written it, no standing `gates —`; `review: last <date> · debriefs since N · drift since: hook-ask · hook-block · classifier-deny · waived`; and `▲ another MIND session is live`); any other session gets one dim line. Rows cut to the band's width keep the uncut text in a **hover card**; an initiative
  id links to its card on the board page (`/#card-<id>`, only for open / waiting / running cards — the page has anchors for exactly those); tracker / PR links, the remote auth auth strip and peer "open it in `<folder>`" rows
  are **not ported** (no tracker, no remote auths, no role folders until `80-coordinator-live`; the code carries the TODO). **One data path** (as decided 10-21): everything is a file `agents/bin/board` renders on node1,
  fetched through the engine (`$.http.fetch`; LAN or WireGuard only): `board.json` every 60 s, `agents.json` and `pipelines.json` every 30 s, plus a refetch after a turn. board.json gained `review` and `alarms.recent_denies`
  for this mod (counts and dates only, H3-scanned; `gates` stays null until something writes `agents/state/evals/gates.last`) and may later carry `topics` (`80-work-alignment` M3: coloured ■ before rows). If `agents.json`
  is unreachable the role is unknowable and the Adjutant board is drawn without its own row. `/board` opens a pane with every priority, the threads waiting on the owner, every Ask the owner card, an **Agents (24 h)** list, the
  autonomous actions of the last 24 h, the brief and spend. Zero model tokens; reads the board, writes nothing. `ADJUTANT_BOARD_URL` in the environment overrides the board.json URL (the two siblings are derived from it).
  r2 (2026-10-26): every area is a headed block; the pane draws Pipelines with a sub-heading per item (still true). r3 (0.3.0, 2026-10-28, `80-review13`): the re-budget above — the 10-28 render probe
  (`agents/state/evals/mod-render-probe-2026-10-28.md`) showed the 8-row band spent four rows on alarms chrome and drew no priority and no coordinator / strategist row; the live roster's `STRAT` / `COORD` spellings and `✓` rows had never been in a fixture.
  Tests: `hooks/register.test.tsx` (31, pass 2026-10-28 under Claude Code 2.1.306 with `claude plugin test`; the fixtures from 0.3.0 on are cut from the live `board.json` / `agents.json` / `pipelines.json`).
- `idle-cache-guard/` — **a mode, shipped `off` until the Pro plan** (0.2.0, `80-review13`; the owner 2026-10-28: sessions were closing on their own "too often", and tokens are "not a concern" right now).
  **`agents/state/idle-guard.json` is the switch** — edit the file and commit; **no settings change**. The mod reads it at session start, on each Stop and on each timer tick. `mode`: `off` (ships so — the mod does nothing: no timer,
  notice or prompt), `warn` (a notice at `warn_after_min`, default 45, **never a prompt**), `close` (the notice, then at `close_after_min`, default 50, a close-out prompt — or a keep-alive while a background task will wake the
  session — before the 1-hour prompt cache lapses; the 0.1.0 behaviour). Minutes are 5–720; a missing file, bad JSON, a bad key or type falls back to `off` / the default, never to `close`. Proposed for 2026-11-03 onward (Pro): `close`, 45/50.
  **Seats are exempt** (`exempt_title_prefixes`, shipped `* COORD`, `* STRAT`, `COORD`, `STRAT`; any case): the persistent coordinator and strategist live through idle and close on the adjutant's `close out` or at 12 h. The engine exposes no
  session title (`$.session` has an id, not a title), so the mod finds its row in the board's `agents.json` by the first 8 characters of its session id (same URL and `ADJUTANT_BOARD_URL` override as adjutant-board) and reads the title there.
  **Limits:** a session the roster does not list (another machine) counts as ordinary; when the roster cannot be read the notice still comes but **no prompt is sent**; a `✓ COORD` (closed) title is not a seat unless `✓` is added to the list.
  Adapted from the kit: the macOS `osascript` line is dropped, and the close-out text says: commit, update the spec Status/Log, name what is in flight, stop. In `close` it **submits prompts on its own** into an idle attended session.
  Calls (`claude plugin validate`): `$.clock.after`, `$.env.get`, `$.fs.read`, `$.http.fetch`, `$.prompt.submit`, `$.session.id`, `$.ui.log`, `$.ui.status`, `$.ui.toast`; env read `ADJUTANT_BOARD_URL`.
  Tests: `hooks/register.test.ts` (63, pass 2026-10-28 under Claude Code 2.1.306; the three kit tests had been failing there — their stubs answered `{}`, which this engine refuses — and were rewritten).

## Where a band is drawn — terminal, Desktop, VS Code, and (observed) Remote Control sessions

Claude Code's docs (`https://code.claude.com/docs/en/plugins/mods/overview`, "Where mods run") say *"Drawing is narrower: what a mod draws appears in the terminal, the Desktop app, and the VS Code extension"* and list Remote Control
from claude.ai or the mobile app as *"Yes, in the session on your machine | In the terminal on your machine"* — hooks run, drawing stays on the host. **That is not what happens on this install.** Observed 2026-10-28 (the owner, reported through the
overmind; not re-tested by the worker that wrote this section): **the band now draws in Remote Control sessions on his phone** with this Claude Code version (node1's `claude` 2.1.306 hosting the session). Treat the docs table as behind the
build; re-check after a Claude Code update. `claude -p` still runs hooks and draws nothing. The phone's row budget and width are the engine's `maxRows` / `bodyColumns` (the band is composed for exactly those — see the 8-row / 60-column and 14-row / 100-column
renders in `mods/adjutant-board/hooks/register.test.tsx`), and there is **no pointer on a phone, so the hover card is unreachable there** — what must be read on a touch screen has to fit the cut line (state words come first in every role line for that reason).
The floating `https://board.infra.example/band` page stays as the fallback for any client that does not draw the band (`docs/work-board.md` §`/band`; the page copies this mod's look and header).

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
