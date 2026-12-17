# Overlord state — the overlord's memory (spec 80)

*Read fully on every wake; rewritten before every stop. Sections are fixed; edit rows.*

Last wake: 2026-09-30 20:45–21:05 CDT — operator asked to pick up from the last session; one new ask (a podcast app): 40-subscription-site-audio verified and merged; the 40-podcast-app brief written and dispatched 20:54. (Fixture: adapted from the real state file, with names and details replaced.)

## Open initiatives

| id | spec | brief | model | dispatched | status | report |
|---|---|---|---|---|---|---|
| 80-work-board | 80 (operator request + overmind recommendation) | `briefs/80-work-board.md` | sonnet, 80 t, $8 | 2026-09-30 22:47 | RUNNING — read-only LAN page rendered on the host from this file, runs/ and the cost table; five columns; build and stage, apply attended | pending |
| 40-music-library | 40 (music home, phase 1) | `briefs/40-music-library.md` | sonnet, 80 t, $8 | 2026-09-30 22:30 | RUNNING — read-only inventory of the music shares plus a tagging proposal; proposal goes to design-review and then the operator before anything moves | pending |
| 40-podcast-app | 40 (custom podcast app) | `briefs/40-podcast-app.md` | sonnet, 120 turns, $12 | 2026-09-30 21:22 | RUNNING (overseer exited 21:45; report unread). Builds the app and stages it. Next: the overlord reads and verifies the report, then the operator exports the feed list and tests on a phone | pending |
| 30-account-cleanup | 30 (step 6) | `briefs/30-account-cleanup.md` | opus, 100 turns | 2026-09-29 12:10 | BUILD DISPATCHED (sprint 1 of 3). Fact-check and design-review done. Next: security and optimization verdicts, then the overlord reviews the drafts | pending |
| 40-subscription-site-pull | 40 (log owed) | `briefs/40-subscription-site-pull.md` | opus, 90 turns | 2026-09-17 21:17 | DESIGN MERGED 09-17 (nothing applied on the cluster). REOPENED 09-23 pending ask #18; owner: overlord | pending |

## Recently closed

| id | closed | outcome | report |
|---|---|---|---|
| 70-pod-sweep | 2026-09-30 | Live: a daily sweep deletes dead pods, un-suspended 04:37 | `reports/70-pod-sweep-20260930-2128.md` |
| 40-podcast-player | 2026-09-30 | Superseded by 40-podcast-app (custom app chosen over a stock player) | `reports/40-podcast-player-20260930-1950.md` |
| 40-subscription-site-audio | 2026-09-30 | Merged, staged; apply gated on the backfill completing 10-01 | `reports/40-subscription-site-audio-20260930-1822.md` |
| 40-subscription-site-backfill | 2026-09-30 | Merged, armed; a one-time 12 h backfill runs 00:05 10-01 | pending |
| 20-outage-detection | 2026-09-30 | Merged (partial); milestones M1–M4 deployed, kill tests staged | `reports/20-outage-detection-20260930-1204.md` |
| 80-export-cut | 2026-09-30 | Export cut made; the hand-over is the operator's | `reports/80-export-cut-20260930-0930.md` |
| 40-file-share | 2026-09-27 | Live: a share link, verified | `reports/40-file-share-20260927-1100.md` |
| 50-reader-app | 2026-09-25 | Live (empty); admin created, SSRF check passed | `reports/50-reader-app-20260925-0002.md` |
| 40-photo-companions | 2026-09-24 | Design merged, dormant; staged not applied, ask #18 open | `reports/40-photo-companions-20260924-1500.md` |
| 42-offline-library | 2026-09-18 | Live; first fetch complete, two steps and a phone subset owed | `reports/42-offline-library-20260918-1030.md` |

*(Earlier closed initiatives — none predate this table; full original rows are in the archive directory.)*

## Ask the owner (A2 actions staged, decisions pending)

| # | asked | initiative | what | staged where | answer |
|---|---|---|---|---|---|
| 22 | 2026-09-29 | 30-account-cleanup | **Two calls only you can make (neither blocks the build):** (1) **Timing** — close the old accounts now or wait for v1. (2) **Scope** — whether the shared login is in scope; the answer changes two drafts. | `briefs/30-account-cleanup.md` App. A (Questions) | |
| 21 | 2026-09-26 | 40-file-share | (a) RESOLVED 09-27 (rate limiting tested; DNS live) — remaining: set the domain in the photo app's settings. (b) **Download quality:** preview or original for the public link. | `docs/file-share.md` | |
| 18 | 2026-09-24 | 40-photo-companions | **Photo add-ons — your steps (all in UIs, mint credentials):** (1) create a non-admin user and a read-only key. (2) mint a second key on your own account. | `k8s/photos/kiosk.yaml` (staged, not applied) | |

*(24 answered rows are archived with their answers; ids not listed here are closed.)*

## Watching (events or conditions to check on next wake)

- **40-subscription-site-backfill morning check (10-01 after 12:05):** `kubectl -n media logs job/backfill-20261001` should end with a clean summary; if it errors, reopen 40-subscription-site-audio.
- **40-subscription-site-audio apply gate:** runbook step 1–7; apply only after the backfill completes, then run the library scan.
- **20-outage-detection kill tests:** window 2026-10-01 10:00–18:00 CDT set; the overlord confirms the window before anything is killed.
- **40-file-share owed:** the operator sets the domain; download-quality pick (ask #21 b).
- **50-readeck:** restore drill owed once data exists.
- **export hand-over:** send the tarball (checksum verified; copies on two shares).
- **40-podcast-player:** delete the `init/40-podcast-player` branch and worktree once `40-podcast-app` merges.
- **40-photo-companions:** dormant; staged not applied (`k8s/photos/kiosk.yaml`, steps in ask #18).
- **42-offline-library owed:** PDF tier (attended) and a portable-drive image.
- **Operator's own items (non-Claude):** write the tick script in a manual session and install its timer.
- **Photo app v3.2.4:** self-cleared a schema-drift WARN, benign this time; if it recurs, open an initiative.
- A persistent notification **`parcels_stale`** (since 09-24 03:30 UTC) never surfaced to the operator; check on the next wake.
- **Storage recovery (10-01 next-wake checks):** the 03:17 backup run lands; the subscription-site job resumes.
- Disk rebalance (about 18 TB, 2.5–3.5 days, parity-valid): optional, do after the backfill.
- Login refresh expiry 2026-10-07 16:50 CDT — every headless dispatch fails after it until refreshed.
- **Usage goal:** run the usage report and read the plan-usage table at each overmind review.

*(Resolved Watching items as of this compaction are archived verbatim in the archive directory.)*

## Notes to self

- **2026-09-30 operator: usage goal is to move down one plan tier — "a general goal".** Measured in the usage table; revisit at the next review.

- 2026-09-17 operator: **the account migration goes LAST** — "put it to the side".

- Briefs live in `agents/state/briefs/<id>.md`; the directory was created 2026-09-17 by the overlord.

- v0: initiatives open only from the operator's asks or an alert (spec 80 Q4).

- **2026-09-30 (this compaction):** overlord.md was rewritten to the close-out rule in the overlord prompt; older wake history sits in the archive.
