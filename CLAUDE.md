# Working rules for this repository

This repository is an agent framework: a set of Claude Code roles (an attended adjutant, a coordinator, a
strategist, per-task overseers and workers), the hooks that gate what they may do, and the prompts and tools
that tie them together. `agents/ROUTING.md` is the operational page every role reads; the rules below bind
every session that works here.

## Rules that do not bend

1. **Decisions D1–D24 in the roadmap's decision log are LOCKED.** Do not reopen one because it seems suboptimal. If a step genuinely cannot proceed as written, log the blocker in the spec's Log, do the safe subset, and stop — do not improvise around a locked decision.
2. **Update the spec you touched.** Every session amends that spec's `Status:` line and adds a dated Log entry saying what changed. A phase without its named artifacts committed is not complete.
3. **Git is Claude-managed (D14).** Sessions end with a commit and push. Never ask the owner to run git — he does not operate it. Origin is a bare repo on the file server; if it is unreachable, a local commit is sufficient and is not a blocker.
4. **No secrets in the repo, ever.** Tokens Claude consumes live in Bitwarden Secrets Manager (D19) — fetch in-process with `bws secret get <name>` and never echo a value into output, a file, or a transcript. Proton Pass is the human vault. Memory files hold pointers, not literals. `docs/secrets-map.md` has the non-secret name→ID map.
5. **Domain separation (D2).** `people.example` = identity/humans, `shop.example` = commerce (email only), `infra.example` = ALL infrastructure, zero email. Never cross them: no CNAMEs between zones, no mail on infra.example, no services on the mail domains.
6. **The break-glass email address is never written into this repo** or into any file, memory, or transcript.
7. **Every new service or automation gets an availability tier at design time** — the model lives in [`docs/mail-platform.md`](docs/mail-platform.md) §2 and is part of the decision process, not advisory (the owner, 2026-07-31). The two rules that bite most often: ⛔ **DESKTOP is the owner's desktop computer and is NOT always on — nothing unattended may depend on it** (no scheduled Claude sessions, no "the 24/7 box"; last resort only, flagged as such), and **alarms never live on the box they watch** (the parcels staleness alert on HA Green is the pattern). Tier T4 (hard-availability: receiving mail, break-glass) is never self-hosted.

