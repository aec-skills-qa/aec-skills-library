#!/usr/bin/env python3
"""Create the isolated branch the write phases run on (PR-1, F2.5).

Runs **only** with ``--write``. Without the flag the skill behaves exactly as it
always did: read-only, no branch, no commits. This script is the door, and it is
locked by default.

Preconditions, all refusals rather than warnings:

- must be a git repo (nothing to roll back to otherwise)
- **clean working tree** — with uncommitted changes we cannot separate our writes
  from the user's, so we could not roll back without destroying their work
- HEAD not detached (there would be no branch to return to)
- the branch name must be new — we never reuse or overwrite an existing branch

What it records in ``evidence/<ts>/workspace.json`` is the way home: the original
branch and the original SHA. That file has a dedicated writer for exactly this
reason — losing it means losing the record of where the user was.

It never pushes. Publishing is the human's decision, made after reading the diff.

Usage:
    python3 setup_workspace.py <project_root> <evidence_dir> <timestamp>
Exit: 0 created · 2 precondition refused
"""

import json
import sys
from pathlib import Path

from _evidence_paths import validate_evidence_dir
from _git_workspace import (
    BRANCH_PREFIX, WorkspaceError, create_branch, current_branch, dirty_files,
    head_sha, is_repo, untracked_files,
)

REFUSED_EXIT = 2


def _refuse(message: str, hint: str = "") -> None:
    """Abort with a reason the human can act on."""
    sys.stderr.write(f"workspace recusado: {message}\n")
    if hint:
        sys.stderr.write(f"  → {hint}\n")
    sys.exit(REFUSED_EXIT)


def check_preconditions(root: Path) -> tuple[str, str]:
    """Verify the repo is safe to branch from; return (branch, sha) to come back to."""
    if not is_repo(root):
        _refuse(f"{root} não é um repositório git",
                "sem git não há como desfazer o que escrevermos")
    dirty = dirty_files(root)
    if dirty:
        _refuse(
            f"árvore suja ({len(dirty)} arquivo(s) com alterações não commitadas)",
            "commite ou guarde suas alterações antes. Não conseguimos distinguir o "
            "que é seu do que é nosso — e sem isso o rollback apagaria o seu trabalho. "
            f"Primeiros: {', '.join(dirty[:3])}",
        )
    branch = current_branch(root)
    if branch is None:
        _refuse("HEAD destacado", "faça checkout de uma branch antes de rodar com --write")
    sha = head_sha(root)
    if sha is None:
        _refuse("não consegui ler o HEAD", "o repositório tem algum commit?")
    return branch, sha


def build_workspace(root: Path, timestamp: str) -> dict:
    """Create the branch and return the record of how to get back."""
    original_branch, original_sha = check_preconditions(root)
    untracked = untracked_files(root)
    branch = f"{BRANCH_PREFIX}{timestamp}"
    create_branch(root, branch)
    return {
        "branch": branch,
        "original_branch": original_branch,
        "original_sha": original_sha,
        "pushed": False,
        # Stated, not hidden: git cannot restore what it does not track, and we
        # refuse to run `git clean`. If a mutation tool rewrites one of these, we
        # cannot put it back. The user gets to decide with that on the table.
        "untracked_not_restorable": untracked,
        "note": (
            "Nada foi enviado para o remoto. Para voltar ao seu estado anterior: "
            f"git checkout {original_branch}. Para descartar tudo o que a avaliação "
            f"escreveu: git branch -D {branch}."
        ),
    }


def main() -> None:
    """Entry point: create the workspace branch and persist workspace.json."""
    if len(sys.argv) < 4:
        sys.stderr.write("usage: setup_workspace.py <project_root> <evidence_dir> <timestamp>\n")
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    evidence_dir = validate_evidence_dir(sys.argv[2])
    if evidence_dir is None:
        sys.stderr.write(f"error: not an evidence/<ts> directory: {sys.argv[2]}\n")
        sys.exit(1)
    try:
        workspace = build_workspace(root, sys.argv[3])
    except WorkspaceError as exc:
        _refuse(str(exc))
    (evidence_dir / "workspace.json").write_text(
        json.dumps(workspace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(workspace, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
