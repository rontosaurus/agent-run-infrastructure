# Rotation — carry, successor, ✓, archive (every ADJ, MIND and JOB session; ROUTING §9, the owner 2026-10-17)

Run this at the H6 notice (150K context, or a resume after ≥55 min idle), at a close-out where work continues, when
this session is on Fable, or when the owner says "rotate". Why: a successor starts from a 2–5 KB carry plus a ≤6 KB wake
view instead of re-writing 150K+ of context after an idle gap — the largest single cost component (audits 09-30, 10-01).
Needs the `claude-code-remote` tools (`create_session`, `set_session_title`, `archive_session`). Without them
(headless, `cs`), write the carry and stop at step 3 — say so in one line.

`<role>` is the prompt name: `adjutant` (ADJ; `overlord` before 2026-10-25), `overmind` (MIND), `coordinator` (COORD; star `star-COORD`, `rotate record --role COORD`, carry `agents/state/carry/coordinator.md`), `strategist` (STRAT; star `star-STRAT`, `rotate record --role STRAT`, carry `agents/state/carry/strategist.md`), `job` (JOB). `<carry>` is `agents/state/carry/<role>.md`;
a JOB uses `agents/state/carry/job-<first 8 of its session id>.md` because several run at once.

1. **Write the carry** (`<carry>`, replacing the previous one; 2–5 KB). Line 1: `<role> · <date> · <why rotating> ·
   <this session's full id>`. Then five sections, in this order, with these exact headings:
   - `## URGENT in flight` — each item with its ask number / brief path / jobs file;
   - `## waiting on the owner` — asks and the phrase that clears each;
   - `## done this session` — one line each, with commits;
   - `## open, not urgent`;
   - `## lost on clear:` — any running subagent or watcher, and what the successor must re-check.
   Run `agents/bin/rotate check <carry>`; fix what it names.
2. **Close the books.** `agents/bin/usage session` (keep the output for the last message) and `agents/bin/usage scan`.
3. **Commit** the carry and state: `git add agents/state && git commit -m "carry: <role> <date>" && git push origin main`
   (a JOB on a branch commits where the brief says; the carry file is the one thing it must land on `main`).
4. **Create the successor** with `create_session`, or where it does not exist `mcp__ccd_session__start_session` (initiation `user_asked`, context `fresh`, `use_worktree` false, same cwd/model/title/prompt; its `local_…` id works with `role-ticket`): model = this session's model, permission mode = this session's mode
   (auto), title `* <ROLE> - <what> (cont.)` (a JOB: `JOB - <what> (cont.)`), prompt exactly
   `Read agents/prompts/<role>.md and follow it. Continue from carry: <carry> — read it first, then the wake view.`
   For `coordinator` the prompt **starts with the role word** (the role guard reads it), cwd `~/sessions/roles/coordinator/`, model
   `claude-sonnet-5-5`, title `* COORD - <date> (cont.)`: `coordinator, day <date>, continuing. Read
   /home/agent/framework/agents/prompts/coordinator.md and follow its "Live session" section. Continue from carry: <carry>.`
   For `strategist` the same shape, cwd `~/sessions/roles/strategist/`, model `claude-opus-5-5`, title `* STRAT - <date> (cont.)`: `strategist, day <date>, continuing.
   Read /home/agent/framework/agents/prompts/strategist.md and follow its "Live session" section. Continue from carry: <carry>.`
   Keep the returned id. If the call fails, stop here: this session stays the starred one; log `drift` kind
   `rotation-failed` with the error and tell the owner.
5. **Move the star and record the close**, in one command:
   `agents/bin/rotate record --role <ROLE> --old <this id> --new <successor id> --carry <carry> --title "✓ <ROLE> - <what>" --star-title "* <ROLE> - <what> (cont.)"`
   It writes `agents/state/sessions/star-<ROLE>` (`<successor id>\t<title>`; only while it still names this session — else it says
   `NOT moved` and the successor's first turn settles it; COORD/STRAT: the row only, the successor writes the star) and the `closed.tsv` row `eval carry`
   audits. (A JOB has no star in the session list, but `star-JOB` still names the latest successor so a stale
   predecessor can find it.) Then one `agents/bin/act` line per rotation: what · undo (`unarchive the predecessor,
   restore the previous star-<ROLE>`) · proof (the `closed.tsv` row).
6. **Retitle and clear.** `set_session_title` on this session: `✓ <ROLE> - <what>`, then `archive_session` on self (the
   sweep would do it within a day; doing it now is what "clear" means). If a `clear_session` tool exists for Remote
   Control sessions, use it instead and keep the same id — no successor needed; say so in the report. Last message:
   "rotated → <successor id>" and the `usage session` block from step 2.

## Adjutant card (H6 size notice; the owner, 2026-11-04)

The adjutant does not act on the size notice below 250k: say nothing about it and carry on. At a size notice of 250k or more
(`~Nk tokens — every turn now re-reads`), ask with `AskUserQuestion`: one inline card, three answers, never while another card or
an H4 ask is pending. The cap is a cost decision and compaction is never the answer.
- **Clear and continue:** on a `session_…` tab (phone-started): steps 1–2, commit, then tell him to type `/clear` and then `adjutant continue`. It keeps the tab and the id (measured 11-05); a peer's `/clear` by `send_message` does not work. On any other tab, or if `/clear` fails: steps 1–6 above; if step 4 is refused, keep the committed carry and tell him.
- **End session:** the close-out he would get from `close out`, seats included.
- **Keep working:** carry on; the card returns at the next size notice (350k, then each +100k).

The idle notice and "rotate" are unchanged, and any other role still rotates at 150K.

## The successor's first turn

Read the carry, run `agents/bin/rehydrate`, run `session-title.md` On start steps 2–4 (always — `rotate record` writes no
field 3, and a start may have taken the star meanwhile; `--expect` settles it), and say in **one line** what you picked up and which `lost on clear` items you re-checked. Do
not reread the predecessor's transcript. Delete nothing from the carry; the next rotation replaces it.

## Close without continuing

A close-out where nothing continues writes no carry: `agents/bin/rotate record --kind done --role <ROLE> --old <id>
--carry - --title "✓ <ROLE> - <what>"`, then retitle `✓` and (ADJ/MIND) `agents/bin/star --clear-if <ROLE> <id>` as `session-title.md` says.
