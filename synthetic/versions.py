"""Which code a run used, so that a result can be tied to it."""
import subprocess
import sys
from functools import cache
from pathlib import Path

import agent_memory
import leanagent


def _git(folder, *command):
    try:
        done = subprocess.run(["git", "-C", str(folder), *command], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return done.stdout.strip() if done.returncode == 0 else "unknown"


@cache
def versions():
    """One line for each package: the tree of its folder, the commit it was run from, and whether
    its files had been changed since that commit."""
    found = {"python": sys.version.split()[0]}
    for module in (leanagent, agent_memory):
        folder = Path(module.__file__).parent
        changed = _git(folder, "status", "--porcelain", "--", ".")
        # The tree is of the package's own folder, so it stays the same when other files are added.
        found[module.__name__] = (f"package tree {_git(folder, 'rev-parse', 'HEAD:./')[:12]} "
                                  f"at commit {_git(folder, 'rev-parse', 'HEAD')[:12]}"
                                  + (", with changes that are not committed" if changed not in ("", "unknown") else ""))
    return found
