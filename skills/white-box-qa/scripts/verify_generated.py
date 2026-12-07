#!/usr/bin/env python3
"""Run the generated tests and classify what happened (PR-6, F3.6).

A generated test that was never executed is not a deliverable, it is a guess with
syntax highlighting. This runs each one and forces the outcome into one of three
buckets — there is no fourth, and none of them is "looks right":

``passed``
    The test runs and is green. It covers a path the suite never reached. Keep it,
    commit it, and let the coverage delta prove it was worth writing.

``failed``
    The code does not do what the test expected. **This is the interesting case, and
    it is ambiguous on purpose.** Either we just found a real bug — the most valuable
    thing this whole skill can produce — or the generated test is simply wrong. The
    agent must decide by *reading*, and a suspected bug goes to F4.5 to be refuted
    like any other finding. What must never happen is shipping a red test.

``error``
    It did not even run (import error, syntax error, missing fixture). That is a
    defective generated test. Discard it. It is not a finding about the project.

Guarded like every write phase: a wbqa/ branch must be active, the runner comes from
a closed allowlist, and no shell metacharacter ever reaches a process.

Usage:
    python3 verify_generated.py <project_root> --runner="pytest -q" --files=a.py,b.py
Exit: 0 (the outcome is in the JSON, a failing test is not a script error) · 2 refused
"""

import json
import shlex
import sys
from pathlib import Path

from _git_workspace import WorkspaceError, current_branch, is_ours
from _safe_runner import NOT_FOUND_EXIT_CODE, run_argv

# Test runners only. A "runner" that is not one of these is not a runner.
RUNNERS: frozenset = frozenset({"pytest", "jest", "go", "cargo", "rspec", "mvn", "npm", "ng"})

# `python -m pytest` is NOT the same command as `pytest`: the module form prepends
# the cwd to sys.path, the console script does not. A project whose imports are
# rooted at the repo (`from src.pay import ...` — the common layout) collects fine
# under one and fails to import under the other.
#
# We learned this by running it: the generated tests passed under `python -m pytest`
# and were reported as "defective, discard" under bare `pytest`. The verifier must
# use the project's OWN invocation — the one already approved in plan_commands.json —
# never one we invented.
MODULE_LAUNCHERS: frozenset = frozenset({"python", "python3", "py"})

SHELL_METACHARS: tuple = (";", "|", "&", ">", "<", "`", "$(", "\n")

DEFAULT_TIMEOUT = 600
REFUSED_EXIT = 2

# Exit codes that mean "the runner ran and tests failed", as opposed to "the runner
# could not start". pytest: 1 = failures, 2 = interrupted, 4 = usage error, 5 = no
# tests collected. Only 1 is an honest test failure.
_PYTEST_FAILURES = 1


def validate_runner(raw: str) -> list[str]:
    """Parse the runner command, refusing anything that is not a test runner.

    Accepts both ``pytest -q`` and ``python -m pytest -q`` — see MODULE_LAUNCHERS for
    why the difference is not cosmetic. In the module form the runner must appear
    immediately after ``-m``: ``python -m http.server`` is not a test runner and is
    refused.
    """
    if any(ch in raw for ch in SHELL_METACHARS):
        raise WorkspaceError(f"runner contém metacaractere de shell: {raw!r}")
    argv = shlex.split(raw)
    if not argv:
        raise WorkspaceError("runner vazio")
    if argv[0] in MODULE_LAUNCHERS:
        if len(argv) < 3 or argv[1] != "-m" or argv[2] not in RUNNERS:
            raise WorkspaceError(
                f"{argv[0]} só é aceito como '{argv[0]} -m <runner>'. "
                f"Runners: {', '.join(sorted(RUNNERS))}"
            )
        return argv
    if argv[0] not in RUNNERS:
        raise WorkspaceError(
            f"'{argv[0]}' não é um runner de teste. "
            f"Permitidos: {', '.join(sorted(RUNNERS))}"
        )
    return argv


def require_workspace(root: Path) -> str:
    """Generated tests only ever run on a branch we created."""
    branch = current_branch(root)
    if not is_ours(branch):
        raise WorkspaceError(f"estamos em '{branch}' — verificação exige o workspace (--write)")
    return branch


def classify(returncode: int, stderr: str) -> str:
    """Map the runner's exit into passed / failed / error.

    The distinction that matters: ``failed`` means the code disagreed with the test
    (a bug, or a bad test — the agent must read to know). ``error`` means the test
    never ran at all, which says nothing about the project and everything about the
    test we wrote.
    """
    if returncode == 0:
        return "passed"
    if returncode == NOT_FOUND_EXIT_CODE:
        return "error"
    lowered = stderr.lower()
    if "error" in lowered and ("import" in lowered or "syntax" in lowered
                               or "collect" in lowered):
        return "error"
    return "failed" if returncode == _PYTEST_FAILURES else "error"


def verify_one(root: Path, runner: list[str], relpath: str, timeout: int) -> dict:
    """Run one generated test file and report what happened."""
    result = run_argv([*runner, relpath], cwd=root, timeout=timeout)
    outcome = classify(result.returncode, result.stderr)
    return {
        "file": relpath,
        "outcome": outcome,
        "exit_code": result.returncode,
        "output_tail": (result.stdout + result.stderr)[-1500:],
        "action": _action(outcome),
    }


def _action(outcome: str) -> str:
    """What the agent must do next. Not advice — the contract."""
    return {
        "passed": "manter e commitar; a cobertura tem que subir",
        "failed": "LER O CÓDIGO. Ou é um bug real (vira achado e vai para a F4.5), "
                  "ou o teste gerado está errado (descartar). Nunca entregar teste vermelho.",
        "error": "teste gerado defeituoso — descartar. Não é achado sobre o projeto.",
    }[outcome]


def verify(root: Path, runner_cmd: str, files: list[str], timeout: int) -> dict:
    """Run every generated test and summarize."""
    require_workspace(root)
    runner = validate_runner(runner_cmd)
    results = [verify_one(root, runner, f, timeout) for f in files]
    return {
        "results": results,
        "passed": [r["file"] for r in results if r["outcome"] == "passed"],
        "failed": [r["file"] for r in results if r["outcome"] == "failed"],
        "errored": [r["file"] for r in results if r["outcome"] == "error"],
    }


def _flag(argv: list[str], name: str, default=None):
    prefix = f"--{name}="
    return next((a[len(prefix):] for a in argv if a.startswith(prefix)), default)


def main() -> None:
    """Entry point: run the generated tests, classify, report as JSON."""
    if len(sys.argv) < 2:
        sys.stderr.write(
            'usage: verify_generated.py <project_root> --runner="<cmd>" --files=a,b\n')
        sys.exit(1)
    root = Path(sys.argv[1]).resolve()
    argv = sys.argv[2:]
    runner_cmd, raw_files = _flag(argv, "runner"), _flag(argv, "files")
    if not runner_cmd or not raw_files:
        sys.stderr.write("error: --runner e --files são obrigatórios\n")
        sys.exit(1)
    files = [f.strip() for f in raw_files.split(",") if f.strip()]
    try:
        summary = verify(root, runner_cmd, files, int(_flag(argv, "timeout", DEFAULT_TIMEOUT)))
    except WorkspaceError as exc:
        sys.stderr.write(f"verificação recusada: {exc}\n")
        sys.exit(REFUSED_EXIT)
    sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
