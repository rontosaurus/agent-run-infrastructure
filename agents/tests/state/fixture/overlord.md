# Overlord state — the overlord's memory (spec 80)

*Read fully on every wake; rewritten before every stop. Sections are fixed; edit rows.*

Last wake: 2026-10-10 11:45 CDT (operator asked for a status sweep; the cache-warm job was built, merged and went live 12:09; the sweep log last ran 10-07 and was flagged). (prev 2026-10-06 08:28 CDT (status only) — verified: the sweep of 10-06 landed 04:53 after a fix; two reports read, one row corrected; Measured sweep on the primary path; 6 of 10 checks green, the rest are noted in the report. Merged sweep on the secondary path; 3 of 12 checks green, the rest are noted in the report. Split sweep on the primary path; 7 of 11 checks green, the rest are noted in the report. Verified sweep on the primary path; 6 of 13 checks green, the rest are noted in the report.) (prev 2026-10-02 19:10 CDT — Merged dns-audit on the primary path; 3 of 14 checks green, the rest are noted in the report. Rolled back dns-audit on the primary path; 9 of 14 checks green, the rest are noted in the report. Merged dns-audit on the primary path; 8 of 14 checks green, the rest are noted in the report.)

## Open initiatives

| id | spec | brief | model | dispatched | status | report |
|---|---|---|---|---|---|---|
| 80-state-size | 80 (state size work; week 1 of the second-brain plan) | `briefs/80-state-size.md` | sonnet, 60 turns, $5 | 10-17 ~23:50 by the overmind | **DISPATCHED.** Shrinks the state file by archiving settled rows byte for byte. Next: the overlord reads the report and checks the byte counts. | pending |
| 80-in-the-loop | 80 (routing section 10) | `briefs/80-in-the-loop.md` | sonnet, 60 turns, $5 | 10-17 ~23:50 by the overmind | **DISPATCHED.** Adds a thread register so the operator sees every open topic. Next: review the diff, then run the tests. | pending |
| 20-power-recovery | 20 (step 5) | `briefs/20-power-recovery.md` | design, then a review, then a build | **not dispatched** | DESIGN owed. Needs the facts file first; will be dispatched after the operator answers ask #48. | pending |
| 40-backup-check | 40 | `briefs/40-backup-check.md` | sonnet $2.4 | 09-20 18:19 | **MERGED 09-20.** Operator said "yes to the first five, no to the sixth." Apply is staged; verify the restore drill after. | `reports/40-backup-check-20260920-1819.md` |
| 20-dns-audit | 20 | `briefs/20-dns-audit.md` | opus $3.2 + sonnet $3.6 | 09-18 (3 rounds) | **DESIGN MERGED r3 09-19** (verify 6/7, 5/5, 5/5). Done: nothing further owed. | `reports/20-dns-audit-20260919-2100.md` |
| 40-photo-sync | 40 | `briefs/40-photo-sync.md` | sonnet $1.8 | 09-12 20:52 | **MERGED 09-14.** Live since 09-14; no open items. | `reports/40-photo-sync-20260914-0900.md` |

## Recently closed

| id | closed | outcome | report |
|---|---|---|---|
| 40-backup-check-0 | 2026-09-08 | Verified backup-check on the secondary path; 7 of 13 checks green, the rest are noted in the report. Verified backup-check on the primary path; 3 of 14 checks green, the rest are noted in the report. | `reports/40-backup-check-0-20260908.md` |
| 40-dns-audit-1 | 2026-09-09 | Staged dns-audit on the staging path; 6 of 11 checks green, the rest are noted in the report. Documented dns-audit on the primary path; 7 of 12 checks green, the rest are noted in the report. | `reports/40-dns-audit-1-20260909.md` |
| 40-photo-sync-2 | 2026-09-10 | Documented photo-sync on the secondary path; 4 of 10 checks green, the rest are noted in the report. Split photo-sync on the secondary path; 8 of 11 checks green, the rest are noted in the report. | `reports/40-photo-sync-2-20260910.md` |
| 40-cert-renewal-3 | 2026-09-11 | Measured cert-renewal on the primary path; 7 of 10 checks green, the rest are noted in the report. Split cert-renewal on the primary path; 7 of 11 checks green, the rest are noted in the report. | `reports/40-cert-renewal-3-20260911.md` |
| 40-disk-health-4 | 2026-09-12 | Re-run disk-health on the secondary path; 7 of 13 checks green, the rest are noted in the report. Measured disk-health on the staging path; 7 of 13 checks green, the rest are noted in the report. | `reports/40-disk-health-4-20260912.md` |
| 40-mail-relay-5 | 2026-09-13 | Measured mail-relay on the staging path; 4 of 11 checks green, the rest are noted in the report. Applied mail-relay on the primary path; 7 of 12 checks green, the rest are noted in the report. | `reports/40-mail-relay-5-20260913.md` |
| 40-log-rotation-6 | 2026-09-14 | Documented log-rotation on the staging path; 5 of 13 checks green, the rest are noted in the report. Reviewed log-rotation on the secondary path; 3 of 10 checks green, the rest are noted in the report. | `reports/40-log-rotation-6-20260914.md` |
| 40-cache-warm-7 | 2026-09-15 | Documented cache-warm on the staging path; 4 of 12 checks green, the rest are noted in the report. Staged cache-warm on the staging path; 6 of 10 checks green, the rest are noted in the report. | `reports/40-cache-warm-7-20260915.md` |
| 40-feed-import-8 | 2026-09-16 | Merged feed-import on the secondary path; 7 of 12 checks green, the rest are noted in the report. Measured feed-import on the secondary path; 5 of 14 checks green, the rest are noted in the report. | `reports/40-feed-import-8-20260916.md` |
| 40-tag-cleanup-9 | 2026-09-17 | Re-run tag-cleanup on the secondary path; 9 of 13 checks green, the rest are noted in the report. Merged tag-cleanup on the primary path; 5 of 13 checks green, the rest are noted in the report. | `reports/40-tag-cleanup-9-20260917.md` |
| 40-queue-drain-10 | 2026-09-18 | Merged queue-drain on the primary path; 8 of 12 checks green, the rest are noted in the report. Split queue-drain on the secondary path; 9 of 13 checks green, the rest are noted in the report. | `reports/40-queue-drain-10-20260918.md` |
| 40-thumbnail-pass-11 | 2026-09-19 | Reviewed thumbnail-pass on the secondary path; 6 of 12 checks green, the rest are noted in the report. Verified thumbnail-pass on the staging path; 5 of 11 checks green, the rest are noted in the report. | `reports/40-thumbnail-pass-11-20260919.md` |
| 40-index-rebuild-12 | 2026-09-20 | Split index-rebuild on the primary path; 6 of 10 checks green, the rest are noted in the report. Applied index-rebuild on the staging path; 4 of 11 checks green, the rest are noted in the report. | `reports/40-index-rebuild-12-20260920.md` |
| 40-report-digest-13 | 2026-09-21 | Rolled back report-digest on the staging path; 9 of 13 checks green, the rest are noted in the report. Merged report-digest on the primary path; 6 of 13 checks green, the rest are noted in the report. | `reports/40-report-digest-13-20260921.md` |
| 40-token-rotation-14 | 2026-09-22 | Documented token-rotation on the staging path; 4 of 13 checks green, the rest are noted in the report. Documented token-rotation on the staging path; 8 of 13 checks green, the rest are noted in the report. | `reports/40-token-rotation-14-20260922.md` |
| 40-mount-watch-15 | 2026-09-23 | Measured mount-watch on the secondary path; 6 of 11 checks green, the rest are noted in the report. Staged mount-watch on the primary path; 4 of 11 checks green, the rest are noted in the report. | `reports/40-mount-watch-15-20260923.md` |
| 40-pod-sweep-16 | 2026-09-24 | Applied pod-sweep on the secondary path; 4 of 10 checks green, the rest are noted in the report. Re-run pod-sweep on the secondary path; 4 of 12 checks green, the rest are noted in the report. | `reports/40-pod-sweep-16-20260924.md` |
| 40-alert-tuning-17 | 2026-09-25 | Reviewed alert-tuning on the primary path; 4 of 13 checks green, the rest are noted in the report. Documented alert-tuning on the staging path; 7 of 14 checks green, the rest are noted in the report. | `reports/40-alert-tuning-17-20260925.md` |
| 40-backup-check-18 | 2026-09-26 | Measured backup-check on the primary path; 8 of 14 checks green, the rest are noted in the report. Split backup-check on the secondary path; 8 of 10 checks green, the rest are noted in the report. | `reports/40-backup-check-18-20260926.md` |
| 40-dns-audit-19 | 2026-09-27 | Re-run dns-audit on the secondary path; 9 of 14 checks green, the rest are noted in the report. Rolled back dns-audit on the staging path; 6 of 13 checks green, the rest are noted in the report. | `reports/40-dns-audit-19-20260927.md` |
| 40-photo-sync-20 | 2026-09-28 | Merged photo-sync on the staging path; 8 of 13 checks green, the rest are noted in the report. Verified photo-sync on the primary path; 3 of 11 checks green, the rest are noted in the report. | `reports/40-photo-sync-20-20260928.md` |
| 40-cert-renewal-21 | 2026-09-29 | Re-run cert-renewal on the primary path; 3 of 12 checks green, the rest are noted in the report. Split cert-renewal on the primary path; 3 of 10 checks green, the rest are noted in the report. | `reports/40-cert-renewal-21-20260929.md` |
| 40-disk-health-22 | 2026-10-01 | Split disk-health on the primary path; 7 of 10 checks green, the rest are noted in the report. Measured disk-health on the secondary path; 3 of 10 checks green, the rest are noted in the report. | `reports/40-disk-health-22-20261001.md` |
| 40-mail-relay-23 | 2026-10-02 | Applied mail-relay on the secondary path; 6 of 11 checks green, the rest are noted in the report. Reviewed mail-relay on the staging path; 7 of 12 checks green, the rest are noted in the report. | `reports/40-mail-relay-23-20261002.md` |
| 50-mail-relay | 2026-10-09 | Re-run mail-relay on the primary path; 3 of 13 checks green, the rest are noted in the report. | `reports/50-mail-relay-20261009.md` |
| 50-token-rotation | 2026-10-12 | Re-run token-rotation on the staging path; 6 of 12 checks green, the rest are noted in the report. | `reports/50-token-rotation-20261012.md` |
| 50-index-rebuild | 2026-10-14 | Merged index-rebuild on the primary path; 3 of 12 checks green, the rest are noted in the report. | `reports/50-index-rebuild-20261014.md` |

- 2026-09-15 closed bullet: Reviewed report-digest on the staging path; 9 of 11 checks green, the rest are noted in the report. Documented report-digest on the primary path; 4 of 14 checks green, the rest are noted in the report.
  continuation line of that bullet: Measured report-digest on the primary path; 8 of 14 checks green, the rest are noted in the report.

*(Earlier closed initiatives are in the archive directory.)*

## Ask the owner (A2 actions staged, decisions pending)

| # | asked | initiative | what | staged where | answer |
|---|---|---|---|---|---|
| 48 | 2026-10-13 | 20-power-recovery | **Two calls only you can make:** (1) which devices stay up on battery; (2) whether the shutdown order may change. Verified power on the secondary path; 5 of 10 checks green, the rest are noted in the report. | `briefs/20-power-recovery.md` | |
| 51 | 2026-10-13 | 40-backup-check | **Operator next:** approve the purge of the old copy once the restore drill passes. | `docs/backup.md` section 4 | |
| 28 | 2026-10-01 | 20-dns-audit | Confirm the resolver order after the audit; still waiting on the second site. | `k8s/dns/audit.yaml` (staged, not applied) | pending |
| 101 | 2026-09-03 | 40-dns-audit-1 | Reviewed dns-audit on the secondary path; 5 of 11 checks green, the rest are noted in the report. | `docs/dns-audit.md` | Operator: "go ahead, dropped" — done 09-03 |
| 102 | 2026-09-04 | 40-photo-sync-2 | Applied photo-sync on the secondary path; 7 of 14 checks green, the rest are noted in the report. | `docs/photo-sync.md` | Operator: "go ahead, dropped" — done 09-04 |
| 103 | 2026-09-05 | 40-cert-renewal-3 | Applied cert-renewal on the secondary path; 9 of 11 checks green, the rest are noted in the report. | `docs/cert-renewal.md` | Operator: "go ahead, declined" — done 09-05 |
| 104 | 2026-09-06 | 40-disk-health-4 | Rolled back disk-health on the secondary path; 9 of 11 checks green, the rest are noted in the report. | `docs/disk-health.md` | Operator: "go ahead, declined" — done 09-06 |
| 105 | 2026-09-07 | 40-mail-relay-5 | Documented mail-relay on the staging path; 5 of 10 checks green, the rest are noted in the report. | `docs/mail-relay.md` | Operator: "go ahead, applied" — done 09-07 |
| 106 | 2026-09-08 | 40-log-rotation-6 | Reviewed log-rotation on the staging path; 5 of 11 checks green, the rest are noted in the report. | `docs/log-rotation.md` | Operator: "go ahead, dropped" — done 09-08 |
| 107 | 2026-09-09 | 40-cache-warm-7 | Re-run cache-warm on the secondary path; 5 of 12 checks green, the rest are noted in the report. | `docs/cache-warm.md` | Operator: "go ahead, applied" — done 09-09 |
| 108 | 2026-09-10 | 40-feed-import-8 | Applied feed-import on the primary path; 4 of 13 checks green, the rest are noted in the report. | `docs/feed-import.md` | Operator: "go ahead, declined" — done 09-10 |
| 109 | 2026-09-11 | 40-tag-cleanup-9 | Measured tag-cleanup on the primary path; 6 of 14 checks green, the rest are noted in the report. | `docs/tag-cleanup.md` | Operator: "go ahead, applied" — done 09-11 |
| 110 | 2026-09-12 | 40-queue-drain-10 | Re-run queue-drain on the secondary path; 5 of 10 checks green, the rest are noted in the report. | `docs/queue-drain.md` | Operator: "go ahead, applied" — done 09-12 |
| 111 | 2026-09-13 | 40-thumbnail-pass-11 | Rolled back thumbnail-pass on the secondary path; 9 of 11 checks green, the rest are noted in the report. | `docs/thumbnail-pass.md` | Operator: "go ahead, closed" — done 09-13 |
| 112 | 2026-09-14 | 40-index-rebuild-12 | Staged index-rebuild on the staging path; 9 of 12 checks green, the rest are noted in the report. | `docs/index-rebuild.md` | Operator: "go ahead, applied" — done 09-14 |
| 113 | 2026-09-15 | 40-report-digest-13 | Rolled back report-digest on the staging path; 6 of 10 checks green, the rest are noted in the report. | `docs/report-digest.md` | Operator: "go ahead, declined" — done 09-15 |
| 114 | 2026-09-16 | 40-token-rotation-14 | Staged token-rotation on the primary path; 3 of 11 checks green, the rest are noted in the report. | `docs/token-rotation.md` | Operator: "go ahead, closed" — done 09-16 |
| 115 | 2026-09-17 | 40-mount-watch-15 | Staged mount-watch on the secondary path; 9 of 14 checks green, the rest are noted in the report. | `docs/mount-watch.md` | Operator: "go ahead, closed" — done 09-17 |
| 116 | 2026-09-18 | 40-pod-sweep-16 | Measured pod-sweep on the primary path; 7 of 14 checks green, the rest are noted in the report. | `docs/pod-sweep.md` | Operator: "go ahead, declined" — done 09-18 |
| 117 | 2026-09-19 | 40-alert-tuning-17 | Verified alert-tuning on the primary path; 9 of 10 checks green, the rest are noted in the report. | `docs/alert-tuning.md` | Operator: "go ahead, declined" — done 09-19 |
| 118 | 2026-09-20 | 40-backup-check-18 | Rolled back backup-check on the primary path; 9 of 11 checks green, the rest are noted in the report. | `docs/backup-check.md` | Operator: "go ahead, applied" — done 09-20 |
| 119 | 2026-09-21 | 40-dns-audit-19 | Reviewed dns-audit on the primary path; 5 of 14 checks green, the rest are noted in the report. | `docs/dns-audit.md` | Operator: "go ahead, declined" — done 09-21 |
| 120 | 2026-09-22 | 40-photo-sync-20 | Split photo-sync on the staging path; 5 of 14 checks green, the rest are noted in the report. | `docs/photo-sync.md` | Operator: "go ahead, closed" — done 09-22 |

*(Answered rows move to the archive; ids not listed here are closed.)*

## Watching (events or conditions to check on next wake)

- **20-power-recovery:** the facts file is owed before the design starts; check the ask #48 answer on the next wake.
- **80-state-size:** after the apply, run the state-size check and confirm the file is under its cap.
- **40-backup-check:** restore drill result due 10-18; the purge waits for it.
- **80-in-the-loop:** review the thread register output once the build merges.
- **Cache-warm job:** first scheduled run 10-18 02:00; read the log the next morning.
- **Token rotation:** next due 2026-11-01; the rotation script is staged, not run.
- **Disk health:** one pending sector on the secondary shelf since 10-12; re-read the counter weekly.
- **Mail relay:** the queue was empty on 10-14; confirm again after the next batch.
- **Certificate expiry:** the staging cert expires 11-20; renewal runs by itself, check the log.
- **backup-check 09-04:** 2026-09-04 Staged backup-check on the primary path; 8 of 12 checks green, the rest are noted in the report. Re-run backup-check on the secondary path; 7 of 14 checks green, the rest are noted in the report.
  continuation of the backup-check bullet: Rolled back backup-check on the secondary path; 4 of 14 checks green, the rest are noted in the report.
- **cert-renewal 09-06:** 2026-09-06 Staged cert-renewal on the secondary path; 7 of 10 checks green, the rest are noted in the report. Re-run cert-renewal on the primary path; 7 of 10 checks green, the rest are noted in the report.
  continuation of the cert-renewal bullet: Staged cert-renewal on the primary path; 4 of 13 checks green, the rest are noted in the report.
- **log-rotation 09-08:** 2026-09-08 Split log-rotation on the secondary path; 3 of 14 checks green, the rest are noted in the report. Verified log-rotation on the staging path; 8 of 14 checks green, the rest are noted in the report.
  continuation of the log-rotation bullet: Documented log-rotation on the secondary path; 6 of 10 checks green, the rest are noted in the report.
- **tag-cleanup 09-10:** 2026-09-10 Documented tag-cleanup on the primary path; 4 of 11 checks green, the rest are noted in the report. Reviewed tag-cleanup on the primary path; 9 of 10 checks green, the rest are noted in the report.
  continuation of the tag-cleanup bullet: Documented tag-cleanup on the staging path; 7 of 10 checks green, the rest are noted in the report.
- **index-rebuild 09-12:** 2026-09-12 Merged index-rebuild on the staging path; 5 of 14 checks green, the rest are noted in the report. Documented index-rebuild on the secondary path; 7 of 11 checks green, the rest are noted in the report.
  continuation of the index-rebuild bullet: Reviewed index-rebuild on the staging path; 7 of 14 checks green, the rest are noted in the report.
- **mount-watch 09-14:** 2026-09-14 Re-run mount-watch on the secondary path; 4 of 14 checks green, the rest are noted in the report. Reviewed mount-watch on the secondary path; 4 of 13 checks green, the rest are noted in the report.
  continuation of the mount-watch bullet: Staged mount-watch on the staging path; 3 of 13 checks green, the rest are noted in the report.
- **backup-check 09-16:** 2026-09-16 Re-run backup-check on the staging path; 3 of 11 checks green, the rest are noted in the report. Rolled back backup-check on the primary path; 4 of 12 checks green, the rest are noted in the report.
  continuation of the backup-check bullet: Merged backup-check on the primary path; 8 of 12 checks green, the rest are noted in the report.
- **cert-renewal 09-18:** 2026-09-18 Staged cert-renewal on the staging path; 4 of 13 checks green, the rest are noted in the report. Applied cert-renewal on the secondary path; 3 of 13 checks green, the rest are noted in the report.
  continuation of the cert-renewal bullet: Re-run cert-renewal on the primary path; 8 of 11 checks green, the rest are noted in the report.
- **Keep me:** 2026-09-05 a standing reminder that never moves. <!-- keep -->

*(Resolved Watching items are archived in the archive directory.)*

## Notes to self

- 2026-10-12 operator: the usage goal is unchanged; read the plan-usage table at each review.

- Briefs live in `agents/state/briefs/<id>.md`; the overlord rewrites rows to the close-out rule before every stop.

- v0: initiatives open only from the operator's asks or an alert.
