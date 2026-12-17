# Agent-run infrastructure, with the controls you would want on a person

Claude Code agents operate my infrastructure: a Kubernetes node, storage, a media stack, home
automation and the jobs around them. This repo is the framework that decides **who** does each piece
of work, **what they may touch**, and **how their claims get checked** before anyone believes them.

It is a homelab, and I am its only human operator. The problem is not a homelab problem. Any team
that lets agents change real systems has to answer the same three questions:

1. **Who checks the work?** An agent that plans, executes and reviews in one context is marking its
   own homework.
2. **Is "done" true?** A confident summary reads the same whether or not the change worked.
3. **What can it never do?** Nothing separates "restart a pod" from "delete a volume" except the
   model's judgment in that moment.

## One failure, and what it became

The rules said every agent's report gets its claims re-run before a merge. A review of the framework
found that **8 of the last 8 reports had no record of it**. The step was in the prompt, everyone
agreed with it, and it never happened.

So the rule moved out of the prompt and into the tool. [`agents/bin/merge`](agents/bin/merge) now
refuses a branch that has no verification record. A waiver is possible, and it writes a log line the
next review reads.

That is the whole method: watch where an agent's judgment fails, then turn that spot into something a
machine checks. [`LESSONS.md`](LESSONS.md) has eight of these, each with a date and the file where the
rule lives now.

## How it works

```mermaid
flowchart LR
  O([Owner]) <--> A[Adjutant<br/>decides with the owner]
  A -- handoff --> C[Coordinator<br/>routes and tracks]
  C -- brief --> V[Overseer<br/>one per initiative, own branch]
  V --> W[Workers<br/>make the changes]
  V -. asks .-> S[Specialists<br/>read-only review]
  V -- report with checks --> C
  C --> G{Checks re-run<br/>and recorded?}
  G -- yes --> M[(main)]
  G -- no --> V
  H[[Hooks: never / owner's hand / fair game]] -.-> A & C & V & W
  M --> L[Drift log, notes, evals] --> R[Framework review<br/>with the owner] -- changes the rules --> H
```

- **The one who judges is not the one who changes.** Security and design reviewers have no
  way to make a change. A reviewer that can fix the problem will fix it, and then it is reviewing
  itself.
- **Claims are commands, not sentences.** Every report ends in a `Claim | Verify with | Expected`
  table, and [`agents/bin/verify`](agents/bin/verify) re-runs each row.
- **Limits are hooks, not requests.** Some actions are refused in every mode. Some wait for the
  owner's tap. Everything else is fair game, logged and undoable, so the agents are useful as well as
  safe. See [`agents/ROUTING.md`](agents/ROUTING.md) §2.
- **The model fits the work.** Reading is cheap, doing is mid-range, judging is expensive. Unattended
  runs have turn and budget caps.
- **The rules are tested like code.** Every real block and every false alarm becomes a regression
  case. A property-based test also generates shell commands and runs whatever the guards allow in a
  locked-down sandbox: its first run found 31 distinct ways around them, which is also how I know
  what pattern matching cannot do ([`agents/fv/`](agents/fv/)).
- **The framework is reviewed too.** A separate role reads the logs, proposes changes to the rules,
  and may only make them with the owner present. It is biased toward deleting things.

## What carries over to a team

I have run this alone, not with a team, so this table is an argument and not a result.

| A team already has | The equivalent here | Why agents need it |
|---|---|---|
| Change approval | Three lists: never, owner's hand, fair game | Approving everything trains people to click yes. Approve the few things you cannot undo. |
| Code review | Read-only specialists, and a merge that needs a verification record | Agents produce more changes than people can read. Review has to start from evidence. |
| Least privilege | Tools limited per role, and guards that check commands before they run | A role's permissions should hold even when its prompt is wrong. |
| Audit trail | Briefs, reports, waivers and a drift log, all in git | "Why did this change?" needs an answer after the session is gone. |
| On-call and postmortems | Diagnosis before any restart, and failures that become rules or test cases | The same mistake should cost you once. |
| Budgets | A model per role, and caps per run and per day | Cost is a design decision, not a surprise at month end. |

**What I would adopt first**, in order, because each is useful without the next: the claim table in
every agent report; the short list of things an agent may never do, enforced by a hook; a read-only
reviewer; and only then anything that runs unattended.

## Where this is going

Agents are getting good enough that the hard part is no longer "can it do the task". It is how much
authority to hand over, and on what evidence. My working answer is that **autonomy is earned per
action, and the log is how it is earned**. In practice:

- **The unattended loop still only proposes.** It wakes daily, checks state and writes what it would
  do. Moving it to act is a separate decision that its record has not yet earned.
- **Permissions should loosen as well as tighten.** A gate that is always waived is in the wrong
  place. An early approval scheme was replaced for exactly that reason.
- **More rules move from prose to proof.** The handoff and locking protocols are modelled in TLA+, and
  merges that touch them re-run the model.

## Limits, plainly

- One operator, one environment. Nothing here is a benchmark.
- The guards match patterns in command text. They stop mistakes, not a determined adversary.
- It catches wrong facts and skipped steps much better than it catches a persuasive bad design.
- It is written for Claude Code. The ideas are portable; the hooks and role files are not.

## Reading it

| You have | Read |
|---|---|
| 5 minutes | This page, then [`LESSONS.md`](LESSONS.md) |
| 15 minutes | [`agents/ROUTING.md`](agents/ROUTING.md): the roles, models, gates and report format every agent reads |
| An hour | [`agents/hooks/`](agents/hooks/), [`agents/eval/`](agents/eval/) and [`agents/fv/`](agents/fv/): the enforcement and its tests |
| A question about how it evolved | `git log --reverse`: one commit per day the framework changed |

To run the tests: `bash run-tests.sh`. They need bash, git, jq and Python 3, and no network, model or
cluster. Tests that depend on the private parent repo are skipped by name and listed in
[`agents/tests/PRIVATE-DEPS.txt`](agents/tests/PRIVATE-DEPS.txt).

**To install something like this yourself**, use the kit:
[rontosaurus/overlord](https://github.com/rontosaurus/overlord). It is a smaller, generalized version
with a guided setup. One naming difference: the role called *adjutant* here is called *overlord* in
the kit, which was its name until October 2026.

## How this repo was cut

The framework lives inside a private infrastructure repo, next to real network details, people and
services, so its own history cannot be published. This repo is a **replay**: for each day the
framework changed, one commit holds its files as they stood that evening, with a message summarizing
that day's work. The dates are real. The commits are reconstructions.

Names, hosts and domains are replaced (`node1`, `infra.example`, "the owner"), and every commit is
scanned for leaks. Files that could not be cleaned are left out. Operational state such as reports and
logs is not included, and some links point to private documents that are not here.

The code and documents were written with Claude, under these rules. The decisions are mine.

## License

[MIT](LICENSE)
