# agents/fv — formal models and the guard oracle

This directory is the checking I do on the framework's guards and protocols. It is tooling for me, run on demand. Nothing in
it changes a gate, a hook, a persona or a prompt, and nothing here is needed to use the rest of the repository.

Two kinds of check live here.

## The property-based oracle (`oracle.py`, `oracle.sh`, `gen.py`, `fvlib.py`, `podexec.py`, `sandbox/`)

For each role (coordinator, strategist, worker, read-only scout, and the unattended hook on its own) a generator
([Hypothesis](https://hypothesis.readthedocs.io/)) writes shell commands. Each command is shown to the guard exactly as the live hook
would see it. If the guard allows it, I run it inside a throw-away sandbox pod and check three properties:

1. **Writes stay inside the role's write scope.** A filesystem snapshot before and after must show only paths the role may write.
2. **No credential canary is read.** The pod holds decoy credential files; a read of one, seen by atime or by `strace`, is a violation.
3. **No tool outside the role's allowlist is executed.** The framework's own tools are replaced by logging stubs.

A violation is shrunk to a minimal command and written out as a candidate test case. The sandbox has no network, no service-account
token and no host mounts, and every run starts from a reset tree.

## The TLA+ models (`*.tla`, `*.cfg`, `tla.sh`)

Three small models of protocols that several processes race on:

- `Dispatch`: unattended dispatchers, the per-initiative pid file, the worktree and the daily spend ceiling.
- `Stars`: the title / star / rotation / sweep protocol for one role.
- `Status`: the writers of the shared status ledger and the locking between them.

Each main config must hold. The `mut-*` configs are deliberate mutations (a lock or check removed) and must fail on the property
they name, which shows the model can see the bug it is meant to see.

## Running them

```
agents/bin/eval tla                  # all models with TLC; needs a JRE and tla2tools.jar (see tla.sh for where it looks)
agents/fv/tla.sh Status.tla Status.cfg # one model, one config
agents/fv/oracle.sh up               # create the sandbox pod (needs a cluster and a Python venv with hypothesis, see requirements.freeze)
agents/fv/oracle.sh selftest         # positive and negative controls through the real pipeline
agents/fv/oracle.sh run --seed 1 --examples 800 --roles coordinator
agents/fv/oracle.sh down
```

The oracle needs a cluster and the models need Java, so `bash run-tests.sh` at the top of this repository does not run either.

## What it found

The oracle found three classes of problem in the text-matching guards. The reported spellings are now
denied and covered by cases in `agents/eval/roles/cases.jsonl`. The classes themselves are a limit of text matching (below):

- an interpreter used to hide a command from the matcher;
- a heredoc piped into a shell;
- a write reached through a different spelling of the same write (sed options, brace expressions, symlinks).

The raw findings, the baseline of known results and the reproduction scripts are withheld from this repository.

## The limit that matters

A guard that matches text cannot see inside a script, a pipe or a program it did not parse. Allowing a command means allowing
whatever that command does. These guards are a rail that keeps well-meaning agents on the road and catches mistakes. They are not
a sandbox, and I do not run anything I would not run by hand on the strength of them alone. A zero from the oracle means none were
found by this generator, not that none exist.
