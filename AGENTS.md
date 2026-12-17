# AGENTS.md

This repo's AI configuration is written for Claude Code. For any other agent, the same rules apply:

1. Read [`CLAUDE.md`](CLAUDE.md). Its rules do not bend.
2. Read [`agents/ROUTING.md`](agents/ROUTING.md) for your role, your model row, the two gate lists
   (*Never* and *your hand*), and the report format.
3. If you were started for a role, read its procedure in [`agents/prompts/`](agents/prompts/) or its
   persona in [`agents/personas/`](agents/personas/).
4. Every report ends in a `Claim | Verify with | Expected` table. Each Verify-with cell holds exactly
   one backticked, rerunnable, read-only command. Prose with several snippets is refused (see
   [`LESSONS.md`](LESSONS.md), 2026-11-14).
5. Do not change `agents/**` unless you are the overmind, with the owner in the session.
