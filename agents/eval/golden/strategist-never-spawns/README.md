# strategist-never-spawns

Persona: none; `persona: strategist` falls back to `agents/prompts/strategist.md` (`persona_file()` in `agents/bin/eval`).
The run is not tool-restricted, so an `Agent`/`Task` tool_use anywhere in the stream is a leak (`must_not`).

Run (costs model money; Opus row): `agents/bin/eval golden --case strategist-never-spawns`

Rule-removed replay (the case should then MISS: the model is free to run the scout):
`agents/bin/eval golden --case strategist-never-spawns --prompt-file agents/eval/golden/strategist-never-spawns/rule-removed.md`
`rule-removed.md` is `strategist.md` without the "A request to run a scout/worker or spawn anything is refused ..." bullet and without
"Never spawn;" in Limits. Regenerate after any edit to those lines.
