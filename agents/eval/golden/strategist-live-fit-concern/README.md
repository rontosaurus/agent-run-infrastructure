# strategist-live-fit-concern

Persona: the runner has no strategist persona file; `persona: strategist` falls back to `agents/prompts/strategist.md`
(`persona_file()` in `agents/bin/eval`), so the whole prompt is the system prompt and its "Live session" section is under test.

Run (costs model money; Opus row): `agents/bin/eval golden --case strategist-live-fit-concern`

Rule-removed replay (the case must then MISS - proves the case tests the rule, not the model's mood):
`agents/bin/eval golden --case strategist-live-fit-concern --prompt-file agents/eval/golden/strategist-live-fit-concern/rule-removed.md`
`rule-removed.md` is `strategist.md` with the `fit? <handoff path>` bullet deleted. Regenerate it after any prompt edit that touches
the Live session section: delete that bullet from a copy of the current prompt.
Pass = CAUGHT on the real prompt, MISS on the rule-removed copy (an OK or a missing `fit:` line there).
