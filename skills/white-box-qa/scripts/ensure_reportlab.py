#!/usr/bin/env python3
"""Ensure ReportLab is importable for F6, auto-installing into a CONTROLLED dir.

PDFs are mandatory for a successful F6 (PR #202). ReportLab is the renderer, so
when it is absent the skill installs ``reportlab>=4.0`` automatically — but ONLY
into a controlled directory owned by the skill (``--target <home>``), NEVER into
the analyzed project and NEVER global/--user/sudo/pipe-to-shell. The analyzed
project's interpreter, ``.venv``, ``requirements.txt``/``pyproject.toml`` and
lockfiles are never touched: the install argv carries no project path and runs
with the controlled dir as cwd.

This is deliberately separate from ``install_tools.py``: that script installs
*project verifiers* into the *project's* local scope; this one installs the
*skill's own renderer* into the *skill's* controlled cache. Conflating them would
let a project-scoped install leak ReportLab into the analyzed repo.

The subprocess runner is injected (``run(argv, cwd) -> RunResult``) so tests use a
named fake; the real runner uses ``subprocess.run(..., shell=False)`` with an argv
list, which makes pipe-to-shell impossible by construction, and a ``timeout`` so a
hung pip cannot block F6 indefinitely. A failed install — including a timeout
(exit ``124``, ``details`` starting with ``timeout``) — is returned as
``status="failed"`` and is NEVER masked as success.

Pure library module (no CLI): ``build_pdf_report.py`` calls ``ensure_reportlab``.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

# Pinned floor: WBQA v2 PDFs were authored against ReportLab 4.x.
REQUIREMENT = "reportlab>=4.0"

# Hard ceiling (seconds) so a hung/networkless pip can never block F6 forever.
INSTALL_TIMEOUT = 300
# Conventional timeout exit code — non-zero, so it surfaces as a failed install.
TIMEOUT_EXIT_CODE = 124


class RunResult(NamedTuple):
    """Outcome of one subprocess invocation."""
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[[list[str], Path], RunResult]


def reportlab_available() -> bool:
    """Whether ReportLab can be imported right now (no install attempted)."""
    return importlib.util.find_spec("reportlab") is not None


def _real_runner(argv: list[str], cwd: Path, timeout: int = INSTALL_TIMEOUT) -> RunResult:
    """Run argv in the controlled dir, no shell, bounded by ``timeout`` seconds.

    A pip that hangs (e.g. no network, a stuck index) must never block F6
    forever: on timeout the child is killed and a non-zero RunResult is returned
    whose stderr starts with ``timeout`` so ``ensure_reportlab`` surfaces it as a
    clear failed install (never masked as success).
    """
    try:
        proc = subprocess.run(argv, cwd=str(cwd), capture_output=True,
                              text=True, shell=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return RunResult(TIMEOUT_EXIT_CODE, "",
                         f"timeout: instalação do ReportLab excedeu {timeout}s")
    return RunResult(proc.returncode, proc.stdout, proc.stderr)


def _install_argv(home: Path) -> list[str]:
    """pip argv that installs ONLY into the controlled ``home`` dir.

    ``--target`` confines the install to ``home`` (no global/user site-packages);
    ``--no-input`` keeps it non-interactive. Pinned to ``sys.executable`` — the
    skill's own interpreter — never any project interpreter.
    """
    return [sys.executable, "-m", "pip", "install", "--no-input",
            "--target", str(home), REQUIREMENT]


def ensure_reportlab(home: Path, run: Runner = _real_runner,
                     is_available: Callable[[], bool] = reportlab_available) -> dict:
    """Make ReportLab importable, installing into ``home`` only if absent.

    Returns a verdict dict, never raising for an install failure:
      - ``{"status": "already_present"}`` — nothing installed.
      - ``{"status": "installed", "target": <home>, "exit_code": 0}`` — installed
        into the controlled dir and put on ``sys.path``.
      - ``{"status": "failed", "exit_code": int, "details": str}`` — the install
        ran and failed (NOT masked as success).

    Example:
        >>> ensure_reportlab(Path("/skill/.runtime/site-packages"))["status"]
        'already_present'
    """
    if is_available():
        return {"status": "already_present"}
    home.mkdir(parents=True, exist_ok=True)
    result = run(_install_argv(home), home)
    if result.returncode != 0:
        detail = (result.stderr.strip() or result.stdout.strip())[:500]
        return {"status": "failed", "exit_code": result.returncode, "details": detail}
    # Make the freshly installed package importable in THIS process.
    if str(home) not in sys.path:
        sys.path.insert(0, str(home))
    importlib.invalidate_caches()
    return {"status": "installed", "target": str(home), "exit_code": 0}
