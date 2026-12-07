#!/usr/bin/env python3
"""Resolve PR scope from git diff: changed files relative to a base branch.

Usage:
    python3 scope_diff.py <repo_root> [--base=<ref>]

Output: JSON with {base, files, count}.

Exit codes:
    0 - scope resolved
    1 - no base provided and no upstream detected
    2 - git error
"""

import json
import sys
from pathlib import Path
from typing import Optional

from _git_workspace import git, WorkspaceError


def _discover_upstream(root: Path) -> Optional[str]:
    """Detect git upstream branch (e.g., origin/main).

    Returns None if no tracking branch is set.
    """
    try:
        result = git(["rev-parse", "--abbrev-ref", "@{upstream}"], root, timeout=10)
        if result.returncode == 0:
            upstream = result.stdout.strip()
            return upstream if upstream and upstream != "@{upstream}" else None
    except (WorkspaceError, Exception):
        pass
    return None


def scope_diff(root: Path, base: Optional[str] = None) -> dict:
    """Resolve changed files from git diff.

    If base is None, attempts to discover the upstream branch.
    If no upstream and no base, raises WorkspaceError.

    Returns: {base: <resolved_base>, files: [<file>, ...], count: int}
    """
    if not base:
        base = _discover_upstream(root)

    if not base:
        raise WorkspaceError(
            "no --base provided and no upstream detected. "
            "set --base=<ref> or configure tracking branch (git branch -u <upstream>)"
        )

    try:
        result = git(["diff", "--name-only", f"{base}...HEAD"], root, timeout=10)
        if result.returncode != 0:
            raise WorkspaceError(f"git diff failed: {result.stderr.strip()}")
    except WorkspaceError:
        raise
    except Exception as e:
        raise WorkspaceError(f"git diff error: {e}")

    files = [f.strip() for f in result.stdout.splitlines() if f.strip()]
    return {"base": base, "files": files, "count": len(files)}


def main() -> None:
    """Entry point: resolve scope from argv, print JSON, set exit code."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: scope_diff.py <repo_root> [--base=<ref>]\n")
        sys.exit(1)

    root = Path(sys.argv[1]).resolve()
    if not root.is_dir():
        sys.stderr.write(f"error: not a directory: {root}\n")
        sys.exit(1)

    base = None
    for arg in sys.argv[2:]:
        if arg.startswith("--base="):
            base = arg[7:]

    try:
        result = scope_diff(root, base)
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
        sys.exit(0)
    except WorkspaceError as e:
        sys.stderr.write(f"error: {e}\n")
        sys.exit(1)
    except Exception as e:
        sys.stderr.write(f"fatal: {e}\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
