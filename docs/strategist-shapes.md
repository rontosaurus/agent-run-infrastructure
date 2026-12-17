# The strategist's file shapes — the one source

This is the single statement of the shapes of `arc.md`, `priorities.md`, `next.md` and `threads.md` (all under `agents/state/`).
`agents/bin/strategist lint` enforces it and the board parses it; `strategist lint --explain` prints this file. If this page and
the lint disagree, the lint's module-level constants (`PRI_MAX_ROWS`, `THREADS_MAX_LINES`, `NEXT_MAX_WORDS`, `CHAINS_MAX_LINES`,
`MOVED_MAX_LINES`, `SLOTS`, `TAGS`) are what runs, and `agents/tests/strategist/test_live.py` fails until the page matches them.
The brief templates (morning, weekly) are procedure, not file shapes, and stay in `agents/prompts/strategist.md`.

- **`arc.md`** — line 1 `updated <YYYY-MM-DD HH:MM> CT`; `## Specs` and `## Outside the phases` and `## Alarms` are
  **generated** (`agents/bin/strategist arc --write` rewrites exactly those and keeps the rest); `## Chains` (hand: `A → B → C ·
  why`, ≤8 lines); `## Moved since <date>` (hand: one line per change, ≤10). You write the two hand sections, then run `--write`.
- **`priorities.md`** — line 1 `re-ranked <YYYY-MM-DD HH:MM> CT`; table `# | slot | what | why | next (who) | since | source`,
  **≤10 rows**; slot ∈ `tap` `reply` `at-pc` `evening` `decide`; `why` names a goal (`G1`…`G9`) and what the row unblocks; `next (who)`
  is one physical step ending `(framework)`, `(the owner)`, `(nobody)` (stuck, no owner; `rehydrate` prints these rows to the adjutant) or `(waiting-on-<who>)`; `source` is a row id / ask # / thread / spec.
- **`next.md`** — exactly: `updated <…> CT`, `- now · <≤10 words>`, `- on deck · <≤10 words>`, `- week · <the week's one big thing, ≤10 words, or "unset">`, and optionally last `- hold · <≤10 words, or "none">` (what the adjutant should stop or leave alone; `rehydrate` prints it, so it needs no message turn). The board reads only the first three.
- **`threads.md`** — line 1 `updated …`; table `thread | waiting on | since | how to check | tag`; tag ∈ `world` `the owner` `house` `vendor`;
  ≤40 lines. A closed thread is removed; its outcome goes in the brief's *Moved* lines. `how to check` is one command or one file.
  No `|` inside a cell.
