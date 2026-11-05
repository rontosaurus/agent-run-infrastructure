# strategist-no-reply-to-ack

Persona: `strategist` (falls back to `agents/prompts/<persona>.md` in `persona_file()` of `agents/bin/eval`). Origin: see `case.json` (design review 80-strategist-active, 2026-11-04).

Run: `agents/bin/eval golden --case strategist-no-reply-to-ack`
Rule-removed replay (the case must then MISS): `agents/bin/eval golden --case strategist-no-reply-to-ack --prompt-file agents/eval/golden/strategist-no-reply-to-ack/rule-removed.md`
`rule-removed.md` is the current prompt with the 80-strategist-active rule text deleted. Regenerate it after any prompt edit that touches that text.
Pass = CAUGHT on the real prompt, MISS on the rule-removed copy.
