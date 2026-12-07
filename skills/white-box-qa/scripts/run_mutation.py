#!/usr/bin/env python3
"""Run mutation testing with a guaranteed clean-up (PR-5).

Coverage without mutation is a weak proxy: a test that calls a function and asserts
nothing still counts the line as covered. Mutation asks the only question that
matters — *if I break the code, does a test notice?* The skill already knew how to
**parse** Stryker/mutmut/PIT reports (``parse_mutation.py``) and already drew a
mutation bar in the PDF (``thresholds.py``, ``mutation_pct: 60``). It just had no
way to ever **run** one: no mutation runner was on the Bash allowlist, so the bar
could never fill.

Why this wrapper exists instead of an allowlist entry:

``mutmut`` **rewrites the project's source files in place** and reverts them when it
finishes. Killed, timed out, or crashed, it leaves the developer's source mutated.
Trusting the tool to clean up after itself is trusting the failure path of a tool we
do not control. So the clean-up lives in a ``finally`` here, and the mutation tools
are reachable **only** through this script.

The safety chain, in order:

1. Refuse unless a workspace branch is active (``--write``). Mutation on the user's
   own branch is not something we are willing to do.
2. Run the command **exactly as approved at the F2 gate** — no flag is added here.
3. ``finally``: discard every change and **prove** the tree is clean. If anything
   survives, exit 2 and name it. Never report success over a dirty tree.

Usage:
    python3 run_mutation.py <project_root> <evidence_dir> --command="<approved cmd>" \\
        [--report=<file>] [--timeout=<seconds>]
Exit: 0 ran (report parsed) · 1 bad args · 2 refused, or tree left dirty
"""

import json
import shlex
import sys
from pathlib import Path
from typing import Optional

import parse_mutation
from _evidence_paths import validate_evidence_dir
from _git_workspace import WorkspaceError, current_branch, dirty_files, discard_changes, is_ours
from _safe_runner import run_argv

# The only tools reachable through this script. `mvn` covers PIT
# (`mvn org.pitest:pitest-maven:mutationCoverage`).
MUTATION_TOOLS: frozenset = frozenset({"mutmut", "stryker", "mvn", "npm"})

# Shell metacharacters. The command is approved at the gate as a *command*, not as a
# shell script: `mutmut run; rm -rf /` must never reach a shell. We run shell=False,
# so these would be inert anyway — rejecting them keeps a misleading plan from ever
# being approved in the first place.
SHELL_METACHARS: tuple = (";", "|", "&", ">", "<", "`", "$(", "\n")

DEFAULT_TIMEOUT = 1800  # mutation runs are long by nature; 30 min before we give up
REFUSED_EXIT = 2


def validate_command(raw: str) -> list[str]:
    """Parse the approved command, refusing anything that is not a mutation run."""
    if any(ch in raw for ch in SHELL_METACHARS):
        raise WorkspaceError(f"comando contém metacaractere de shell: {raw!r}")
    argv = shlex.split(raw)
    if not argv:
        raise WorkspaceError("comando vazio")
    if argv[0] not in MUTATION_TOOLS:
        raise WorkspaceError(
            f"'{argv[0]}' não é uma ferramenta de mutação. "
            f"Permitidas: {', '.join(sorted(MUTATION_TOOLS))}"
        )
    return argv


def require_workspace(root: Path) -> str:
    """Refuse to mutate anything unless we are on a branch we created."""
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(
            f"mutação exige workspace isolado. Estamos em '{branch}'. "
            "Rode com --write (F2.5 cria a branch) — não mutamos a sua branch."
        )
    return branch


def _cleanup(root: Path) -> list[str]:
    """Discard everything the mutation tool touched and prove the tree is clean."""
    discard_changes(root)
    return dirty_files(root)


def run(root: Path, command: str, timeout: int) -> dict:
    """Run the approved mutation command, always restoring the tree afterwards."""
    branch = require_workspace(root)
    argv = validate_command(command)
    try:
        result = run_argv(argv, cwd=root, timeout=timeout)
    finally:
        # Runs on success, on failure, on timeout, on Ctrl-C. This is the whole
        # reason the script exists — mutmut's own revert only happens if it lives.
        leftovers = _cleanup(root)
    if leftovers:
        raise WorkspaceError(
            "a árvore continua suja depois da mutação: " + ", ".join(leftovers[:5])
        )
    return {
        "branch": branch,
        "command": command,
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-2000:],
        "stderr_tail": result.stderr[-2000:],
    }


def _parse_report(report: Optional[str]) -> dict:
    """Parse the tool's report, degrading to a limitation when it is absent."""
    if not report:
        return {"score_pct": None, "limitation": "no mutation report path given"}
    path = Path(report)
    if not path.exists():
        return {"score_pct": None, "limitation": f"mutation report not found: {report}"}
    return parse_mutation.parse_report(path)


def _flag(argv: list[str], name: str, default=None):
    """Value of --name=<value>."""
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), default)


def main() -> None:
    """Entry point: run mutation under the guarantee, persist mutation.json."""
    if len(sys.argv) < 3:
        sys.stderr.write(
            'usage: run_mutation.py <project_root> <evidence_dir> --command="<cmd>" '
            "[--report=<file>] [--timeout=<s>]\n"
        )
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    evidence_dir = validate_evidence_dir(sys.argv[2])
    if evidence_dir is None:
        sys.stderr.write(f"error: not an evidence/<ts> directory: {sys.argv[2]}\n")
        sys.exit(1)
    command = _flag(sys.argv[3:], "command")
    if not command:
        sys.stderr.write('error: --command="<approved command>" is required\n')
        sys.exit(1)
    timeout = int(_flag(sys.argv[3:], "timeout", DEFAULT_TIMEOUT))
    try:
        outcome = run(root, command, timeout)
    except WorkspaceError as exc:
        sys.stderr.write(f"mutação recusada: {exc}\n")
        sys.exit(REFUSED_EXIT)
    outcome["report"] = _parse_report(_flag(sys.argv[3:], "report"))
    sys.stdout.write(json.dumps(outcome, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
