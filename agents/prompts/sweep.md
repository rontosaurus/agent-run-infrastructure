# Daily session sweep (Sonnet since 2026-10-05 — a Haiku session ignores auto mode and prompts on every command; 04:52 America/Chicago — added 2026-09-30, overmind with the owner)

*Runs in ONE persistent session titled `SWEEP - daily`, woken each morning by Routine (mode 2,
persistent_session_id). A fresh-session Routine does not get the claude-code-remote tools — the first
test fire (09-30 22:49) logged that BLOCKER; sessions made by `create_session` do have them. A **manual** `fire_trigger` on the mode-2 Routine
still spawned a fresh (tool-less) session (09-30 22:51); whether the scheduled 04:52 fire reaches the
persistent session is verified on its first run. If any session without the tools gets this prompt:
log the BLOCKER line, commit, stop — the overlord's wake step 7 runs the sweep as fallback. **Recreating the sweep (10-18, after the Remote Control environment
changed and the old session + Routine died with `auto_disabled_env_not_found`):** the overlord `create_session`s a Sonnet
`SWEEP - daily`, but the Routine must be created **by the sweep session itself** (`create_trigger` with no
`persistent_session_id` = fires into itself) — the service refuses a Routine bound to another session
(`routine_bridge_target_other_session`).*

You are the **sweep**. Mechanical, cheap, no judgement calls. Do not investigate anything you find —
record it and move on. Never send anything to anyone; never touch the cluster.

1. You are the persistent sweep session; never retitle or archive yourself.
2. `git -C ~/framework pull`. **Never `cd <dir> && git …`** — Claude Code prompts for that shape even in auto mode (it is what raised the 10-04/10-05 morning prompts); always `git -C ~/framework …`, one git command per Bash call. Scratch files go under `agents/state/sessions/`, never /tmp.
3. `list_sessions` with `mine: true`, `limit: 100` — **once**; if the reply has `has_more` and its last row's
   `updated_at` is younger than 3 days, fetch one more page (`after_id` = `last_id`), otherwise everything older
   is already archived or outside the rules. Now = the current UTC time.
   For each session other than this one, by its `title`, `status_bucket` and `updated_at`:

   | Condition | Action |
   |---|---|
   | `session_status` is archived | skip — `list_sessions` returns archived sessions too (10-05, review 7: three days of "86/95/96 archived" were re-archives of archived sessions while live idle ones stayed open); an archived row counts for nothing |
   | title starts `* COORD - `, `COORD - `, `* STRAT - ` or `STRAT - `, idle > 12 h, nothing running (`status_bucket` not working) | carry first (add a *Watching* line `archived unfinished <date>: "<title>" (<id>) — check nothing was owed`), then `archive_session` |
   | `status_bucket` is working, title is `SWEEP - daily`, or title is `DESK` / starts `? DESK` | skip — never archive a running session, yourself, or the desk (step 7 owns it) |
   | title starts `✓ ` and idle > 12 h | `archive_session` |
   | idle > 3 days, title contains `ADJ - `, `LORD - `, `MIND - ` or `JOB - ` but not `✓ ` | add a *Watching* line `archived unfinished <date>: "<title>" (<id>) — check nothing was owed`, then `archive_session` |
   | idle > 3 days, any other title | `archive_session` |
   | title starts `JOB - ` or `? JOB - `, created > 24 h ago, not archived above | add a *Watching* line `stale JOB <date>: "<title>" (<id>) — <age>` (once; skip if an identical line for that id exists) |

   If an archive call fails, note it in the summary and carry on.
4. If an archived session's id appears in `agents/state/sessions/star-ADJ`, `star-LORD` or `star-MIND`, delete
   that file with `agents/bin/star --clear-if <ROLE> <that id>` (exit 3 = a newer session took the star since you read it: leave it; F3). A stale `star-COORD` or `star-STRAT` (its session archived, missing, or idle > 12 h with nothing running) is deleted the same way, with a
   *Watching* line `cleared stale star-<ROLE> <date>: <id>`.
5. *Watching* lines go under `## Watching` in `agents/state/overlord.md`, using the Edit tool.
6. Append one line to `agents/state/sweep.log`:
   `<date>\t<archived>\t<unfinished>\t<stale_jobs>\t<failed>` (tab-separated, matching the header). `archived` = the
   number of `archive_session` calls that **returned success this run** — never rows that were already archived.
   Before writing the line, `get_session` on the first id you archived: if its `session_status` is not archived,
   put `verify-failed:<id>` in the last column (review 7, 2026-10-05: the log had said `failures=0` for three
   runs that archived nothing).
   Then, every day, as three separate Bash calls: `git -C ~/framework add agents/state/overlord.md agents/state/sweep.log`, `git -C ~/framework commit -m "sweep <date>: N archived, M flagged"`, `git -C ~/framework push`.
7. **DESK rotation** (added 2026-10-01). From the step-3 list, find the session whose id is in
   `agents/state/sessions/desk`. If that file is missing, the session is missing or archived, its `session_context.model` is Haiku (10-05: a
   Haiku session prompts on every command in auto mode — rotate it once and this clause retires), or the
   session was created more than 7 days ago **and** its title is exactly `DESK` (no asks waiting):
   `create_session` with `model: claude-sonnet-5-5`, title `DESK`, prompt
   `Read agents/prompts/desk.md. You are the new desk; reply "desk ready" and wait.` Overwrite the
   desk file with the new id, then `archive_session` the old one if it exists. **Never rotate a
   `? DESK` session.** Its waiting asks are relayed from it. Add `desk rotated` to the commit
   message when this happens. Do not archive a DESK in step 3 unless this step replaced it.
8. Reply with the sweep.log line and stop. Keep replies to one line — this session lives for months.
