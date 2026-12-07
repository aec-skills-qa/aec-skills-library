#!/usr/bin/env python3
"""Put the working tree back the way we found it (PR-1).

Called after mutation testing, and on any abort. Mutation tools rewrite the source
in place and revert it themselves — but only if they exit normally. Killed, timed
out, or crashed, they leave the tree mutated. This is the guarantee that does not
depend on their good behavior.

The order matters and is not negotiable:

1. **Refuse unless we are standing on our own branch.** ``git checkout -- .`` on the
   user's branch deletes their uncommitted work. This check is why the branch exists.
2. Discard changes.
3. **Verify the tree is actually clean.** If something is still dirty after the
   discard, we do not shrug and continue — we exit 2 and name the files. A partial
   restore reported as success is worse than a loud failure.
4. Optionally hand the repo back (``--return-to=<branch>``).

Usage:
    python3 restore_workspace.py <project_root> [--return-to=<branch>]
Exit: 0 clean · 2 could not restore (files named on stderr)
"""

import sys
from pathlib import Path
from typing import Optional

from _git_workspace import (
    WorkspaceError, current_branch, dirty_files, discard_changes, is_ours, switch_branch,
)

FAILED_EXIT = 2


def restore(root: Path, return_to: Optional[str] = None) -> list[str]:
    """Discard our changes and prove the tree is clean. Returns leftovers (empty = ok)."""
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(
            f"recusado: estamos em '{branch}', que não é uma branch nossa. "
            "Não descartamos alterações que podem ser suas."
        )
    discard_changes(root)
    leftovers = dirty_files(root)
    if leftovers:
        return leftovers
    if return_to:
        switch_branch(root, return_to)
    return []


def main() -> None:
    """Entry point: restore the tree, failing loudly if anything survives."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: restore_workspace.py <project_root> [--return-to=<branch>]\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    return_to = next(
        (a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--return-to=")), None)
    try:
        leftovers = restore(root, return_to)
    except WorkspaceError as exc:
        sys.stderr.write(f"restore falhou: {exc}\n")
        sys.exit(FAILED_EXIT)
    if leftovers:
        sys.stderr.write(
            "restore INCOMPLETO — a árvore continua suja após o descarte:\n"
            + "".join(f"  {f}\n" for f in leftovers)
            + "  → NÃO continue. Inspecione manualmente antes de qualquer outra coisa.\n"
        )
        sys.exit(FAILED_EXIT)
    sys.stdout.write("árvore restaurada e limpa\n")


if __name__ == "__main__":
    main()
