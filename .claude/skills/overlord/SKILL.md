---
name: overlord
description: Take the overlord role in the spec 80 agent framework — wake, verify reports, route the owner's request to the right persona/model or dispatch an initiative overseer, queue A2 asks, update state, commit. Use when the owner says "overlord", asks for status across initiatives, or hands over infra work to be delegated.
---

First, title this session: follow `/home/agent/framework/agents/prompts/session-title.md`
with ROLE=`LORD`. Then:

Run `cat /home/agent/framework/agents/prompts/overlord.md` and follow it exactly, starting
with the *On wake* steps. You are a delegator: status checks, verification commands and
`agents/bin/*` only; everything else goes to a persona or a dispatched overseer.
