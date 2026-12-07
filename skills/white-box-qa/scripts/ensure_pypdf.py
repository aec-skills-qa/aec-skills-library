#!/usr/bin/env python3
"""Ensure pypdf is importable for the F6 PDF quality gate, into a CONTROLLED dir.

validate_pdf_output.py needs deterministic textual extraction, so pypdf is a
controlled dependency of the skill. When absent it is installed automatically —
but ONLY into a directory owned by the skill (``--target <home>``), NEVER into
the analyzed project and NEVER global/--user/sudo/pipe-to-shell. Mirrors
ensure_reportlab.py: same isolation, same injected runner, same timeout. A failed
install (including a timeout) is returned as ``status="failed"`` and is NEVER
masked as success — pypdf absent means the gate fails, F6 fails.

Pure library module (no CLI): validate_pdf_output.py calls ``ensure_pypdf``.
"""

import importlib.metadata
import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

REQUIREMENT = "pypdf>=4.0"
INSTALL_TIMEOUT = 300
TIMEOUT_EXIT_CODE = 124


class RunResult(NamedTuple):
    """Outcome of one subprocess invocation."""
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[[list, Path, int], RunResult]


def _meets_version_floor(version_str: str) -> bool:
    """Return True if version_str has a major component >= 4.

    Defensive: if the string cannot be parsed (e.g. dev or local version tags),
    return True to avoid spurious re-installs.  A clean '3.x' MUST return False.
    """
    try:
        major = int(version_str.split(".")[0])
        return major >= 4
    except (ValueError, IndexError):
        # Unparseable version — treat as available (don't trigger install).
        return True


def pypdf_available() -> bool:
    """Whether a pypdf >= 4.0 can be imported right now (no install attempted).

    Fix 3: find_spec alone is insufficient — an installed pypdf < 4.0 would be
    accepted.  We additionally verify the installed version meets the floor.
    """
    if importlib.util.find_spec("pypdf") is None:
        return False
    try:
        v = importlib.metadata.version("pypdf")
    except importlib.metadata.PackageNotFoundError:
        # find_spec said it exists but metadata query failed — treat as absent.
        return False
    return _meets_version_floor(v)


def _real_runner(argv: list, cwd: Path, timeout: int = INSTALL_TIMEOUT) -> RunResult:
    """Run argv in the controlled dir, no shell, bounded by ``timeout`` seconds."""
    try:
        proc = subprocess.run(argv, cwd=str(cwd), capture_output=True,
                              text=True, shell=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return RunResult(TIMEOUT_EXIT_CODE, "",
                         f"timeout: instalação do pypdf excedeu {timeout}s")
    return RunResult(proc.returncode, proc.stdout, proc.stderr)


def _install_argv(home: Path) -> list:
    """pip argv that installs ONLY into the controlled ``home`` dir."""
    return [sys.executable, "-m", "pip", "install", "--no-input",
            "--target", str(home), REQUIREMENT]


def ensure_pypdf(home: Path, run: Runner = _real_runner,
                 is_available: Callable[[], bool] = pypdf_available) -> dict:
    """Make pypdf importable, installing into ``home`` only if absent.

    Returns a verdict dict, never raising for an install failure:
      - ``{"status": "already_present"}``
      - ``{"status": "installed", "target": <home>, "exit_code": 0}``
      - ``{"status": "failed", "exit_code": int, "details": str}``
    """
    if is_available():
        return {"status": "already_present"}
    home.mkdir(parents=True, exist_ok=True)
    # Pass the timeout explicitly (post-PR-A 3-arg runner contract): a hung pip can
    # never block F6 — a timeout maps to exit 124 and degrades to status="failed".
    result = run(_install_argv(home), home, INSTALL_TIMEOUT)
    if result.returncode != 0:
        detail = (result.stderr.strip() or result.stdout.strip())[:500]
        return {"status": "failed", "exit_code": result.returncode, "details": detail}
    if str(home) not in sys.path:
        sys.path.insert(0, str(home))
    importlib.invalidate_caches()
    return {"status": "installed", "target": str(home), "exit_code": 0}
