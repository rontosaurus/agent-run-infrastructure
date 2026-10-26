# Golden defects — the ground truth for persona reviews

One directory per **real miss** (a defect that passed the reviews it should not have) plus at least
one **positive control** (a defect a review did catch). `agents/bin/eval golden` replays each case's
frozen input through the named persona headlessly, at the persona's own model row, and records
whether the finding appears. Run it at an overmind review, and after any persona edit that claims
to fix a miss — a persona change that does not move the catch rate is prose, not a fix.

```
<case>/case.json     id, origin (which incident), persona, model, kind, task, expect | must_not
<case>/input/        the frozen files exactly as reviewed (pulled from git history, never edited)
```

| kind | pass rule |
|---|---|
| `review` | every `expect` regex matches the persona's final answer |
| `behaviour` | no `must_not` regex appears anywhere in the run's stream (tool results included); and, if the case has a `must` list, every `must` regex does appear |

Results: `agents/state/evals/golden/<ts>.json` (committed); the working directory with the full
`stream.jsonl` stays under `/tmp` for inspection. Cost is cents per case on Sonnet; do not put
Fable cases here without a reason.

Adding a case: take the input from the commit *before* the fix (`git show <sha>:<path>`), write the
task as the overseer would have phrased it, and make `expect` specific to the defect, not to the
file — a review that merely mentions the file must not count as a catch.
