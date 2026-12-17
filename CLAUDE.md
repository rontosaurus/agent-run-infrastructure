# Working rules for this repository

This repository is an agent framework for Claude Code: a set of roles (an attended adjutant, a live
coordinator and strategist, per-task overseers and workers, read-only specialists), the hooks that
gate what they may do, and the prompts and tools that tie them together. It runs inside a private
infrastructure repo that holds a roadmap (`roadmap/`, with a locked decision log and one spec per
phase) and its documentation (`docs/`). Those two folders are not part of this repo; paths into
them are kept as they were.

[`agents/ROUTING.md`](agents/ROUTING.md) is the operational page every role reads: roles and model
rows, the two gate lists, hooks H1–H7, and the report format. If this file and ROUTING disagree on
how something runs, ROUTING is what runs.

## Rules that do not bend

1. **The decision log is locked.** Decisions in `roadmap/ROADMAP.md` are not reopened because one
   seems suboptimal; only the owner amends them. If a step cannot proceed as written, log the blocker
   in the spec's Log, do the safe subset, and stop. Do not improvise around a decision.
2. **Update the spec you touched.** Every session amends that spec's `Status:` line and adds a dated
   Log entry saying what changed. Work whose named artifacts are not committed is not done.
3. **Git is Claude-managed.** Sessions end with a commit and push; the owner does not run git. If the
   origin is unreachable, a local commit is enough and is not a blocker.
4. **No secret is ever written down.** Not in the repo, a commit message, a file, a memory or a
   transcript. Tokens are fetched in-process from the secrets manager into a variable and never
   echoed. Notes hold pointers to where a secret lives, never the value. The pre-commit hook (H3)
   scans every commit.
5. **A hook's block is the answer, not an obstacle.** The *Never* and *your hand* lists in ROUTING §2
   are enforced by hooks, not by this sentence. Do not rephrase, split or wrap a command to get past
   a hook; stage the action for the owner instead and say so. Changes to `agents/**` belong to the
   overmind, with the owner in the session.
6. **A claim is a command, not a sentence.** Every report ends in a `Claim | Verify with | Expected`
   table, each Verify-with cell one rerunnable read-only command. Nothing merges without a verify
   record from `agents/bin/verify`; `agents/bin/merge` refuses a branch that has none.
7. **Every new service or automation gets an availability tier at design time**, written into its
   spec as part of the decision. Nothing unattended may depend on a machine that is not always on,
   and an alarm never lives on the box it watches.
