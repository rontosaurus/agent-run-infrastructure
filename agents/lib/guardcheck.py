"""guardcheck — is the installed role guard the repo's? One source for agents/bin/board and agents/bin/rehydrate.

GUARD_FILES must equal the GUARD_FILES= line of agents/bin/install (agents/tests/state/test_guardcheck.py compares them).
stale_guard() compares by content and never shells out to `install --check`; it never raises.
"""
import os

GUARD_FILES = ("agents/hooks/role-guard.py", "agents/hooks/role-guard-wrapper.sh", "agents/hooks/guard-bash.sh", "agents/lib/handoff.py")
ALARM_FIX = "agents/bin/install is the owner's hand"


def stale_guard(repo, hooks_dir=None):
    """Basenames of installed guard files that differ from the repo copy. An installed file that is missing or unreadable is
    stale; a repo source that is missing or unreadable has nothing to compare against and is skipped."""
    hooks_dir = hooks_dir or os.environ.get("GUARD_HOOKS_DIR") or os.path.expanduser("~/.claude/hooks")
    out = []
    for rel in GUARD_FILES:
        try:
            with open(os.path.join(repo, rel), "rb") as fh:
                src = fh.read()
        except (OSError, ValueError):
            continue
        try:
            with open(os.path.join(hooks_dir, os.path.basename(rel)), "rb") as fh:
                live = fh.read()
        except (OSError, ValueError):
            live = None
        if live != src:
            out.append(os.path.basename(rel))
    return out
