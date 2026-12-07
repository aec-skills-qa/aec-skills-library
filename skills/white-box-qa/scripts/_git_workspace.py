#!/usr/bin/env python3
"""Git primitives and the write policy for the WBQA workspace (PR-1).

Until now the skill never wrote to the analyzed project. Mutation testing (PR-5)
and test generation (PR-6) do — and mutation testing in particular **rewrites the
source in place and reverts it afterwards**. If it crashes halfway, the developer's
working tree is left mutated. That is not an acceptable failure mode, so the writes
happen on a branch we create and can always throw away.

Everything dangerous is decided here, in code, and never in a prompt:

``is_ours(branch)``
    The single guard that keeps every destructive operation off the user's branch.
    ``git checkout -- .`` on the wrong branch destroys uncommitted work that is not
    ours to destroy. Every restore path calls this first.

Clean tree required
    We refuse to start on a dirty tree. Not fussiness: without a clean baseline we
    cannot tell our changes from the user's, so we cannot roll back without
    guessing — and guessing here means deleting someone's work.

Never, under any flag
    ``push`` · ``merge`` · ``rebase`` · ``reset --hard`` · ``clean`` · ``--force`` ·
    ``--no-verify``. Publishing is the human's decision, and nothing we do should be
    able to reach a remote or rewrite history.

Data + primitives only, no CLI.
"""

from pathlib import Path
from typing import Optional

from _safe_runner import RunResult, run_argv

# Every branch we create starts with this. `is_ours` is the whole safety model:
# a branch outside this namespace is the user's, and we do not write to it.
BRANCH_PREFIX = "wbqa/"

# Refused regardless of caller, flag or gate. Not a warning — an abort.
FORBIDDEN_GIT: frozenset = frozenset({
    "push", "merge", "rebase", "reset", "clean", "cherry-pick", "revert",
    "filter-branch", "gc", "prune", "remote", "submodule",
})
FORBIDDEN_FLAGS: frozenset = frozenset({
    "--force", "-f", "--no-verify", "--no-gpg-sign", "--hard",
})


class WorkspaceError(Exception):
    """A precondition that must stop the run — never swallowed, never retried."""


def git(argv: list[str], root: Path, timeout: int = 120) -> RunResult:
    """Run a git command, refusing anything on the forbidden lists.

    The check is on the *verb and flags*, not on a string match, so it cannot be
    dodged by reordering arguments.
    """
    verb = next((a for a in argv if not a.startswith("-")), None)
    if verb in FORBIDDEN_GIT:
        raise WorkspaceError(f"git {verb} é proibido pela política do workspace")
    forbidden = FORBIDDEN_FLAGS.intersection(argv)
    if forbidden:
        raise WorkspaceError(f"flag proibida: {', '.join(sorted(forbidden))}")
    return run_argv(["git", *argv], cwd=root, timeout=timeout)


def is_ours(branch: Optional[str]) -> bool:
    """True only for a branch this skill created.

    Called before every destructive operation. A False here must abort, never warn:
    it means we are standing on the user's branch.
    """
    return bool(branch) and branch.startswith(BRANCH_PREFIX)


def is_repo(root: Path) -> bool:
    """True when root is inside a git work tree."""
    return git(["rev-parse", "--is-inside-work-tree"], root).returncode == 0


# Our own output surface. It lives inside the project but is not part of the
# project's tree state, and it is untracked by design. Counting it as "dirty" would
# abort every real run — F0 creates evidence/<ts>/ long before F2.5 looks at git.
OURS = ("evidence/",)


def _porcelain(root: Path) -> list[tuple[str, str]]:
    """(status_code, path) for every entry git reports, ours filtered out."""
    result = git(["status", "--porcelain"], root)
    if result.returncode != 0:
        raise WorkspaceError(f"git status falhou: {result.stderr.strip()}")
    entries = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        code, path = line[:2].strip(), line[3:].strip().strip('"')
        if not any(path.startswith(p) for p in OURS):
            entries.append((code, path))
    return entries


def dirty_files(root: Path) -> list[str]:
    """**Tracked** files with uncommitted changes. Empty means git can restore us.

    Untracked files are deliberately excluded: ``git checkout -- .`` cannot restore
    them and ``git clean`` is forbidden, so they are not something we can undo — see
    ``untracked_files``. Conflating the two made the restore verification fail on our
    own ``evidence/`` directory, aborting runs that had in fact restored correctly.
    """
    return [path for code, path in _porcelain(root) if code != "??"]


def untracked_files(root: Path) -> list[str]:
    """Files git does not track — and therefore cannot restore.

    This is a real hole and we state it rather than paper over it: if a mutation tool
    rewrites a source file that was never ``git add``-ed, ``git checkout -- .`` will
    not bring it back, and we refuse to run ``git clean``. The user is warned at F2.5
    and the files are recorded in ``workspace.json``.
    """
    return [path for code, path in _porcelain(root) if code == "??"]


def current_branch(root: Path) -> Optional[str]:
    """Current branch name, or None when HEAD is detached."""
    result = git(["rev-parse", "--abbrev-ref", "HEAD"], root)
    if result.returncode != 0:
        return None
    name = result.stdout.strip()
    return None if name == "HEAD" else name


def head_sha(root: Path) -> Optional[str]:
    """Full SHA of HEAD — the anchor the user returns to."""
    result = git(["rev-parse", "HEAD"], root)
    return result.stdout.strip() if result.returncode == 0 else None


def branch_exists(root: Path, name: str) -> bool:
    """True when the branch already exists — we never reuse or overwrite one."""
    return git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], root).returncode == 0


def create_branch(root: Path, name: str) -> None:
    """Create and switch to a fresh branch. Refuses any name outside our namespace."""
    if not is_ours(name):
        raise WorkspaceError(f"recusado: {name} não está no namespace {BRANCH_PREFIX}")
    if branch_exists(root, name):
        raise WorkspaceError(f"branch {name} já existe — nunca reutilizamos uma branch")
    result = git(["checkout", "-b", name], root)
    if result.returncode != 0:
        raise WorkspaceError(f"não consegui criar {name}: {result.stderr.strip()}")


def discard_changes(root: Path) -> None:
    """``git checkout -- .`` — ONLY on a branch we created.

    This is the most dangerous command in the skill: on the user's branch it would
    silently delete their uncommitted work. The guard is not advisory.
    """
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(
            f"recusado: descarte de alterações na branch '{branch}', que não é nossa. "
            f"Só descartamos em {BRANCH_PREFIX}*."
        )
    result = git(["checkout", "--", "."], root)
    if result.returncode != 0:
        raise WorkspaceError(f"não consegui restaurar a árvore: {result.stderr.strip()}")


def switch_branch(root: Path, name: str) -> None:
    """Switch to an existing branch (used to hand the repo back to the user)."""
    result = git(["checkout", name], root)
    if result.returncode != 0:
        raise WorkspaceError(f"não consegui voltar para {name}: {result.stderr.strip()}")
