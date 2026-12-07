#!/usr/bin/env python3
"""Single sanctioned subprocess runner for external tooling (Windows-safe).

Every tooling subprocess of the skill (npm ci/install, npm audit, and any future
eslint/jest/tsc/ng/npx call) goes through ``run_argv`` so that:
- ``argv[0]`` is resolved via ``shutil.which`` (on Windows, ``npm`` -> ``npm.cmd``),
  falling back to the project's ``node_modules/.bin`` for allowlisted node tools only
  (never ``npx``/``npm exec``),
  and substituted, keeping ``shell=False`` — this fixes the FileNotFoundError that
  a bare ``subprocess.run(["npm", ...], shell=False)`` raises on Windows;
- every expected operational failure becomes a ``RunResult`` (never a traceback in
  the skill flow): unresolved/missing exe -> 127, permission -> 126, timeout -> 124,
  OSError (other OS-level failures, e.g. bad args) -> 1.
"""

import platform as _platform
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple, Optional

# Conventional non-zero exit codes so each failure surfaces as a clear, recorded
# step instead of a hang or a stack trace.
TIMEOUT_EXIT_CODE = 124
PERMISSION_EXIT_CODE = 126
NOT_FOUND_EXIT_CODE = 127


class RunResult(NamedTuple):
    """Outcome of one subprocess invocation."""
    returncode: int
    stdout: str
    stderr: str


def platform_name() -> str:
    """OS name for the exec_log audit trail ('Windows' / 'Linux' / 'Darwin')."""
    return _platform.system()


# Only these node tools may come from the target's node_modules/.bin: the target repo is
# untrusted, so a planted `git`/`npm` there must never shadow a missing system tool.
LOCAL_NODE_TOOLS = frozenset({
    "eslint", "jest", "tsc", "ng", "vitest", "prettier", "karma", "mocha", "stryker",
    "nx", "playwright", "cypress", "c8", "nyc",
})


def _local_node_bin(name: str, cwd: Path) -> Optional[str]:
    """``<cwd>/node_modules/.bin/<name>`` for an allowlisted tool whose real path stays in node_modules."""
    if name not in LOCAL_NODE_TOOLS:
        return None
    modules = (Path(cwd) / "node_modules").resolve()
    found = shutil.which(name, path=str(modules / ".bin"))
    if found and modules in Path(found).resolve().parents:
        return found
    return None


def resolve_executable(name: str, cwd: Optional[Path] = None) -> Optional[str]:
    """Absolute path to ``name`` from PATH, else an allowlisted node tool from ``<cwd>/node_modules/.bin``."""
    resolved = shutil.which(name)
    if resolved is None and cwd is not None:
        resolved = _local_node_bin(name, cwd)
    return resolved


def run_argv(argv: list, cwd: Path, timeout: Optional[int] = None) -> RunResult:
    """Resolve argv[0], run with ``shell=False``, map operational failures to RunResult."""
    resolved = resolve_executable(argv[0], cwd)
    if resolved is None:
        return RunResult(NOT_FOUND_EXIT_CODE, "", f"executable not found: {argv[0]}")
    real_argv = [resolved, *argv[1:]]
    try:
        proc = subprocess.run(real_argv, cwd=str(cwd), capture_output=True,
                              text=True, shell=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return RunResult(TIMEOUT_EXIT_CODE, "",
                         f"timeout: '{' '.join(argv)}' excedeu {timeout}s")
    except FileNotFoundError:
        return RunResult(NOT_FOUND_EXIT_CODE, "", f"executable not found: {argv[0]}")
    except PermissionError as exc:
        return RunResult(PERMISSION_EXIT_CODE, "", f"permission denied: {argv[0]} ({exc})")
    except OSError as exc:
        return RunResult(1, "", f"failed to run {argv[0]}: {exc}")
    return RunResult(proc.returncode, proc.stdout, proc.stderr)
