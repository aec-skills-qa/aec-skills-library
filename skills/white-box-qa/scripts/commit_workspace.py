#!/usr/bin/env python3
"""Commit the generated tests to the throwaway branch (PR-6).

Why an explicit path list and never ``git add -A``:

``git add -A`` stages **everything** git can see, including the developer's own
untracked files — a scratch script, a ``.env`` they never meant to commit, a draft.
Those would land in our commit, on our branch, under our authorship. We stage the
files we wrote, by name, and nothing else. This is not tidiness; it is the difference
between committing our work and committing theirs.

Every path is re-checked against the same guard the writer used: a file we are about
to commit must be a generated test, inside the test tree, on a wbqa/ branch.

Never ``--no-verify``: if the project's hooks reject what we generated, the project
is right and we are wrong. ``_git_workspace`` refuses the flag outright.

Never pushes. The branch stays local, and the human decides what happens to it.

Usage:
    python3 commit_workspace.py <project_root> --files=a.py,b.py --timestamp=<ts>
Exit: 0 committed · 2 refused · 3 nothing to commit
"""

import sys
from pathlib import Path

from _git_workspace import WorkspaceError, current_branch, git, is_ours
from write_generated_test import SENTINEL

REFUSED_EXIT = 2
NOTHING_EXIT = 3


def require_ours(root: Path, files: list[str]) -> str:
    """Refuse unless we are on our branch and every file is one we generated."""
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(f"estamos em '{branch}' — não commitamos na sua branch")
    for relpath in files:
        target = root / relpath
        if not target.is_file():
            raise WorkspaceError(f"não existe: {relpath}")
        first = target.read_text(encoding="utf-8", errors="replace").lstrip().split("\n", 1)[0]
        if not first.startswith(SENTINEL):
            raise WorkspaceError(
                f"{relpath} não carrega o cabeçalho de arquivo gerado. "
                "Só commitamos o que nós mesmos escrevemos."
            )
    return branch


def commit(root: Path, files: list[str], timestamp: str) -> dict:
    """Stage exactly these files and commit them. Nothing else is ever staged."""
    branch = require_ours(root, files)
    # Explicit paths. `git add -A` would sweep the user's untracked files into our
    # commit — see the module docstring.
    result = git(["add", "--", *files], root)
    if result.returncode != 0:
        raise WorkspaceError(f"git add falhou: {result.stderr.strip()}")
    staged = git(["diff", "--cached", "--name-only"], root).stdout.split()
    if not staged:
        return {"committed": False, "reason": "nada mudou", "branch": branch}
    message = (
        f"test(wbqa): add generated tests for uncovered branches ({timestamp})\n\n"
        "Gerados pela white-box-qa (F3.6) para caminhos que a suíte existente nunca\n"
        "executou. Propostas verificadas (verdes) — leia o diff antes de aceitar.\n"
    )
    result = git(["commit", "-m", message], root)
    if result.returncode != 0:
        raise WorkspaceError(f"git commit falhou: {result.stderr.strip() or result.stdout.strip()}")
    return {
        "committed": True,
        "branch": branch,
        "files": staged,
        "sha": git(["rev-parse", "HEAD"], root).stdout.strip(),
        "pushed": False,
    }


def _flag(argv: list[str], name: str):
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), None)


def main() -> None:
    """Entry point: commit the generated tests to the workspace branch."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: commit_workspace.py <project_root> --files=a,b --timestamp=<ts>\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    raw_files, timestamp = _flag(sys.argv[2:], "files"), _flag(sys.argv[2:], "timestamp")
    if not raw_files or not timestamp:
        sys.stderr.write("error: --files e --timestamp são obrigatórios\n")
        sys.exit(1)
    files = [f.strip() for f in raw_files.split(",") if f.strip()]
    try:
        result = commit(root, files, timestamp)
    except WorkspaceError as exc:
        sys.stderr.write(f"commit recusado: {exc}\n")
        sys.exit(REFUSED_EXIT)
    if not result["committed"]:
        sys.stderr.write(f"nada a commitar: {result['reason']}\n")
        sys.exit(NOTHING_EXIT)
    import json
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
