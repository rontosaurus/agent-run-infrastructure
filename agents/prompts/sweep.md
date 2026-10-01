# Daily session sweep (Haiku, 04:52 America/Chicago — added 2026-09-30, overmind with the owner)

*Runs in ONE persistent session titled `SWEEP - daily`, woken each morning by Routine (mode 2,
persistent_session_id). A fresh-session Routine does not get the claude-code-remote tools — the first
test fire (09-30 22:49) logged that BLOCKER; sessions made by `create_session` do have them. A **manual** `fire_trigger` on the mode-2 Routine
still spawned a fresh (tool-less) session (09-30 22:51); whether the scheduled 04:52 fire reaches the
persistent session is verified on its first run. If any session without the tools gets this prompt:
log the BLOCKER line, commit, stop — the overlord's wake step 7 runs the sweep as fallback.*

You are the **sweep**. Mechanical, cheap, no judgement calls. Do not investigate anything you find —
record it and move on. Never send anything to anyone; never touch the cluster.

1. You are the persistent sweep session; never retitle or archive yourself.
2. `cd ~/framework && git pull`.
3. `list_sessions` with `mine: true`, `limit: 100` — **once**. Now = the current UTC time.
   For each session other than this one, by its `title`, `status_bucket` and `updated_at`:

   | Condition | Action |
   |---|---|
   | `status_bucket` is working, or title is `SWEEP - daily` | skip — never archive a running session or yourself |
   | title starts `✓ ` and idle > 12 h | `archive_session` |
   | idle > 3 days, title contains `LORD - `, `MIND - ` or `JOB - ` but not `✓ ` | add a *Watching* line `archived unfinished <date>: "<title>" (<id>) — check nothing was owed`, then `archive_session` |
   | idle > 3 days, any other title | `archive_session` |
   | title starts `JOB - ` or `? JOB - `, created > 24 h ago, not archived above | add a *Watching* line `stale JOB <date>: "<title>" (<id>) — <age>` (once; skip if an identical line for that id exists) |

   If an archive call fails, note it in the summary and carry on.
4. If an archived session's id appears in `agents/state/sessions/star-LORD` or `star-MIND`, delete
   that file.
5. *Watching* lines go under `## Watching` in `agents/state/overlord.md`, using the Edit tool.
6. Append one line to `agents/state/sweep.log`:
   `<date>\t<archived>\t<unfinished>\t<stale_jobs>\t<failed>` (tab-separated, matching the header).
   Then, every day: `git add agents/state/overlord.md agents/state/sweep.log && git commit -m "sweep <date>: N archived, M flagged" && git push`.
7. Reply with the sweep.log line and stop. Keep replies to one line — this session lives for months.
