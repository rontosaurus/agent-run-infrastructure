# Session titles and lifecycle — run first when /adjutant (alias /overlord), /overmind or a JOB starts (the owner's ask, 2026-09-30)

Titles keep the claude.ai/code session list readable. Needs the `claude-code-remote` tools (Remote
Control / claude.ai sessions). If `get_session` is unavailable (SSH+tmux `cs`, headless), skip every
title step in this file without comment.

| Title | Means |
|---|---|
| `* ADJ - <what>` / `* MIND - <what>` | the newest open session of that role — the one to talk to (`* LORD - …` is the pre-2026-10-25 name of ADJ: read it as ADJ until 2026-11-25) |
| `ADJ - <what>` / `MIND - <what>` | older, still open (the star moved on) — prefer the starred one |
| `* COORD - <date>` / `COORD - <date>` | the day's live coordinator (`prompts/coordinator.md`), starred while open; titled by date, not topic; a successor is `* COORD - <date> (cont.)` |
| `* STRAT - <date>` / `STRAT - <date>` | the day's live strategist (`prompts/strategist.md`), starred while open; titled by date; newest open of that role like COORD; a successor is `* STRAT - <date> (cont.)` |
| `JOB - <what>` | a one-off job session, running (no star: several can run at once) |
| `? JOB - <what>` | the job is waiting on the owner (an A2 go, a question) — open it |
| `* <ROLE> - <what> (cont.)` | the **successor** of a rotated session (`rotation.md`) — it carries the star; the predecessor is `✓` and archived |
| `✓ <ROLE> - <what>` | **finished — do not reopen.** The daily sweep archives it within a day |

`ROLE` is `ADJ` for the adjutant (`LORD` before 2026-10-25), `MIND` for the overmind, `COORD` for the coordinator, `STRAT` for the strategist, `JOB` for a job session
(`agents/prompts/job.md`). `<what>` is 2–5 words naming the owner's request ("review 4", "podcast app
verify", "AC not cooling"); if he only said hello, use `wake`.

## On start (ADJ / MIND)

1. `get_session` (no `session_id`) → this session's `id`.
2. Read `agents/state/sessions/star-<ROLE>` (for ADJ also `star-LORD` while it exists — a session started before the rename) (runtime, git-ignored; one line `<session_id>\t<title>`).
   If it exists and names a different session whose stored title starts with `* `, call
   `set_session_title` on that id with the stored title minus its leading `* `. If that call fails
   (archived or gone), ignore it.
3. `set_session_title` on this session: `* <ROLE> - <what>`.
4. Write the star with `agents/bin/star <ROLE> <id> <title>` (it writes `<this id>\t* <ROLE> - <what>\t<cli session id>` to `agents/state/sessions/star-<ROLE>`; the coordinator cannot write that file directly) — **every** role (ADJ, LORD, MIND,
   COORD, STRAT) writes the third field, its CLI session id (`agents/lib/role.sh sid`): liveness checks match that id, never the title, and a star
   without it reads as not live for the coordinator and the handoff check. COORD's and STRAT's `<what>` is the date.

If the topic changes substantially mid-session, repeat 3–4 with the new `<what>` (the star stays here).
Do not list sessions to find stars — the state file is the cheap path (a session list costs ~10k tokens).

A JOB titles itself `JOB - <what>` on start and touches no star file.

## Rotation (`(cont.)`)

When a session rotates (`agents/prompts/rotation.md`) the **star names the successor**: the successor is created titled
`* <ROLE> - <what> (cont.)` (a JOB: `JOB - <what> (cont.)`), `agents/bin/rotate record` writes its id into
`agents/state/sessions/star-<ROLE>`, and the predecessor becomes `✓ <ROLE> - <what>` and is archived at once. On start
the successor skips step 2 (the star already names it); a topic change later drops `(cont.)`.

## On close (every role — the last thing a session does)

When the session's work is done — the overmind's step 6, the adjutant's "Before you stop" after the
push, a JOB's report written — and the owner has nothing further in it:

0. ADJ / COORD / STRAT / MIND: answer `agents/prompts/debrief.md` (five questions) into
   `agents/state/debriefs/<date>-<role>-<sid8>.md` and commit it with the session's state (review 10, 2026-10-25).
1. `set_session_title` on this session: replace the leading `* ` (or `? `, or nothing) with `✓ `.
2. ADJ / COORD / STRAT / MIND: if `agents/state/sessions/star-<ROLE>` (ADJ: or `star-LORD`) names this session, delete that file.
3. Say so in the last message ("closed — ✓ in the list; the sweep archives it").
4. Run `agents/bin/usage session` and put its output, verbatim in a code block, at the end of that last
   message — cost (API list-price equivalent), tokens, context now/peak, idle re-writes (the owner,
   2026-09-30). Every role, JOBs too; if it errors, say so in one line rather than skipping silently.

The `✓` stays visible until the next daily sweep (the owner's choice, 2026-09-30: finished work should
be seen finishing). A session abandoned without this step is caught by the sweep's 3-day rule.

## The daily sweep (`agents/prompts/sweep.md`)

A Routine at 04:52 America/Chicago wakes the persistent Sonnet session `SWEEP - daily` (Haiku until 2026-10-05), which lists sessions once and: archives `✓` sessions idle > 12 h;
archives anything idle > 3 days (skipping sessions that are working); before archiving an unfinished
ADJ/LORD/MIND/JOB it records a *Watching* line so no tracked work lives only in a session; and flags
`JOB` / `? JOB` sessions older than 24 h as stale. **Ongoing work lives in `agents/state/overlord.md`
(and the board), never only in a session** — that is what makes the 3-day archive safe.
