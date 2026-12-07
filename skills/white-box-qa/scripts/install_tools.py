#!/usr/bin/env python3
"""Install a single missing verifier LOCALLY for White-Box QA v2 (SP-1/PR-2, CA-56).

The ONLY sanctioned install path. ADR-0044 authorizes a surgical, behavioral
relaxation of the agent denylist: a verifier may be installed ONLY through this
script, ONLY into the target project's local scope (``npm i -D`` -> project
node_modules; pip -> the project ``.venv`` interpreter via ``python -m pip
install``), NEVER global/sudo/-g/--user/pipe-to-shell. A pip install with no
project ``.venv`` cannot be guaranteed local and degrades to a limitation. The
command list is hardcoded in ``plan_tools.CANDIDATE_INSTALL_TOOLS`` (reused here as
``ALLOWED``); anything off it is refused before any process starts.

Two hard pre-conditions, both read from ``evidence/<ts>/``: the F2 gate must be
``APPROVED`` and the tool's install command must appear verbatim in the approved
``plan_commands.json``. A mandatory post-install audit (``npm audit --json`` /
``pip-audit --json``) aborts on any high/critical vulnerability (pip fails closed
on any reported vuln). Every failure mode — install error, vuln, audit
unavailable — degrades to a recorded ``limitation`` and never propagates.

The subprocess runner is injected (``run(argv, cwd) -> RunResult``) so tests use a
named fake; the real runner uses ``subprocess.run(..., shell=False)`` with an argv
list, which makes pipe-to-shell impossible by construction.

Usage:
    python3 install_tools.py <evidence_dir> <tool>

Exit codes:
    0 - terminal verdict on stdout: {"status": "installed"|"limitation"|"blocked"}
    1 - bad args, invalid evidence_dir, or tool off the allowlist (reason on stderr)
"""

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Callable, Optional

from _evidence_paths import validate_evidence_dir
from plan_tools import CANDIDATE_INSTALL_TOOLS
from _safe_runner import RunResult, TIMEOUT_EXIT_CODE, run_argv

# Shared, hardcoded allowlist (tool -> local-only install command). Widening it
# is a security-relevant change; it lives in plan_tools so plan and install agree.
ALLOWED = CANDIDATE_INSTALL_TOOLS

# Defense-in-depth: even though every command is hardcoded, reject these tokens so
# a future edit that sneaks in a global/privileged/pipe install fails a test here.
FORBIDDEN_TOKENS = frozenset({"-g", "--global", "--user", "sudo",
                              "|", ">", "<", "&", ";", "`", "$("})

# Time-bound install and audit (same discipline as prepare_tooling): a hung
# registry/proxy/lock can never block forever. A timeout maps to exit 124 and
# degrades to a recorded limitation, never a hang.
INSTALL_TIMEOUT = 600
AUDIT_TIMEOUT = 300

# .venv interpreter layouts, probed by file presence (not host OS) so a pip
# install can ONLY ever run through the project's own virtualenv python.
_VENV_LAYOUTS = (("Scripts", "python.exe"),  # Windows
                 ("bin", "python"))          # POSIX

# pip "Successfully installed pytest-cov-4.1.0" -> capture the version tail.
# Template (not compiled): the tool name is interpolated per call, then matched.
_PIP_VERSION_TEMPLATE = r"Successfully installed .*?{name}-(\S+)"


Runner = Callable[[list, Path, int], RunResult]


def _assert_allowed(tool: str) -> str:
    """Return the install command for tool, or raise if off-allowlist/unsafe."""
    command = ALLOWED.get(tool)
    if command is None:
        raise ValueError(f"tool off allowlist: {tool!r} (allowed: {sorted(ALLOWED)})")
    bad = FORBIDDEN_TOKENS & set(command.split())
    if bad:
        raise ValueError(f"forbidden token(s) in install command: {sorted(bad)}")
    return command


def _ecosystem(command: str) -> str:
    """'npm' for npm commands, otherwise 'pip' (the only two registries planned)."""
    return "npm" if command.split()[0] == "npm" else "pip"


def _venv_python(project: Path) -> Optional[Path]:
    """Return the project's .venv interpreter (Windows or POSIX layout), or None.

    Resolved by file presence so 'local-only' is a technical guarantee, not just a
    convention: pip can only run as ``<.venv>/python -m pip``. No .venv -> None.
    """
    for subdir, exe in _VENV_LAYOUTS:
        candidate = project / ".venv" / subdir / exe
        if candidate.exists():
            return candidate
    return None


def _install_argv(ecosystem: str, command: str, venv_python: Optional[Path]) -> list[str]:
    """Executable argv: npm stays local via ``-D``; pip is pinned to the venv
    interpreter (``python -m pip install``), never the ambient pip."""
    if ecosystem == "npm":
        return command.split()
    packages = command.split()[2:]  # drop the canonical 'pip install' prefix
    return [str(venv_python), "-m", "pip", "install", *packages]


def _audit_argv(ecosystem: str, venv_python: Optional[Path]) -> list[str]:
    """Audit command, pinned to the same environment the install targeted."""
    if ecosystem == "npm":
        return ["npm", "audit", "--json"]
    return [str(venv_python), "-m", "pip_audit", "--json"]


def _gate(evidence_dir: Path, command: str) -> Optional[str]:
    """Return a block reason, or None when both F2 pre-conditions are satisfied."""
    metadata = _read_json(evidence_dir / "metadata.json") or {}
    if metadata.get("f2_gate") != "APPROVED":
        return "f2_gate not APPROVED"
    planned = {e.get("command") for e in _read_json(evidence_dir / "plan_commands.json") or []}
    if command not in planned:
        return "install command not in approved plan_commands.json"
    return None


def _audit_blocks(ecosystem: str, audit: RunResult) -> Optional[str]:
    """Return a limitation reason when the audit must block, else None (clean)."""
    if audit.returncode == TIMEOUT_EXIT_CODE:
        return (f"audit timeout (exit {TIMEOUT_EXIT_CODE}) — could not complete, "
                "tool not installed")
    data = _try_json(audit.stdout)
    if data is None:
        return "audit unavailable — could not run or parse audit output"
    if ecosystem == "npm":
        counts = data.get("metadata", {}).get("vulnerabilities", {})
        if counts.get("high", 0) or counts.get("critical", 0):
            return "audit reported high/critical vuln — aborted, tool not installed"
        return None
    # pip-audit lacks a reliable severity field -> fail closed on any reported vuln.
    for dep in data.get("dependencies", []):
        if dep.get("vulns"):
            return "audit reported vuln(s) — aborted, tool not installed"
    return None


def _parse_version(ecosystem: str, tool: str, stdout: str) -> Optional[str]:
    """Best-effort install version from stdout; None when not derivable."""
    if ecosystem == "pip":
        pattern = _PIP_VERSION_TEMPLATE.format(name=re.escape(tool))
        match = re.search(pattern, stdout)
        return match.group(1) if match else None
    return None


def _record(evidence_dir: Path, tool: str, command: str, ecosystem: str,
            install: RunResult) -> dict:
    """Append the installed tool to metadata.json and return the recorded entry."""
    entry = {
        "name": tool,
        "command": command,
        "ecosystem": ecosystem,
        "version": _parse_version(ecosystem, tool, install.stdout),
        "install_hash": hashlib.sha256(
            (command + "\n" + install.stdout).encode("utf-8")).hexdigest(),
    }
    path = evidence_dir / "metadata.json"
    data = _read_json(path) or {}
    data.setdefault("installed_tools", []).append(entry)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return entry


def _install_fail_reason(install: RunResult) -> str:
    """Limitation reason for a failed install (timeout spelled out, exit preserved)."""
    if install.returncode == TIMEOUT_EXIT_CODE:
        detail = install.stderr.strip() or f"timeout ({INSTALL_TIMEOUT}s)"
        return f"install timeout (exit {TIMEOUT_EXIT_CODE}): {detail} — tool not installed"
    return f"install failed (exit {install.returncode})"


def run_install(evidence_dir: Path, tool: str, run: Runner) -> dict:
    """Gate, install locally, audit, and record — the full sanctioned flow.

    Raises ValueError only for an off-allowlist or unsafe tool (caller -> exit 1).
    Every other outcome is a verdict dict: blocked | limitation | installed.

    Example:
        >>> run_install(ev, "pytest-cov", _real_runner)["status"]
        'installed'
    """
    command = _assert_allowed(tool)  # raises on off-allowlist / forbidden token
    block = _gate(evidence_dir, command)
    if block is not None:
        return {"tool": tool, "status": "blocked", "reason": block}

    project = evidence_dir.parent.parent
    ecosystem = _ecosystem(command)
    venv_python = _venv_python(project) if ecosystem == "pip" else None
    if ecosystem == "pip" and venv_python is None:
        return {"tool": tool, "status": "limitation",
                "reason": "no project .venv — local-only pip install requires a project virtualenv"}

    install = run(_install_argv(ecosystem, command, venv_python), project, INSTALL_TIMEOUT)
    if install.returncode != 0:
        return {"tool": tool, "status": "limitation",
                "reason": _install_fail_reason(install)}

    audit_block = _audit_blocks(
        ecosystem, run(_audit_argv(ecosystem, venv_python), project, AUDIT_TIMEOUT))
    if audit_block is not None:
        return {"tool": tool, "status": "limitation", "reason": audit_block}

    entry = _record(evidence_dir, tool, command, ecosystem, install)
    return {"tool": tool, "status": "installed", "entry": entry}


def _read_json(path: Path) -> Optional[object]:
    """Parse JSON at path; None when absent or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _try_json(raw: str) -> Optional[object]:
    """Parse a JSON string; None when it is not valid JSON."""
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def main() -> None:
    """Entry point: validate args + evidence dir, run the flow, print the verdict."""
    if len(sys.argv) != 3:
        _fail("usage: install_tools.py <evidence_dir> <tool>")
    evidence_dir = validate_evidence_dir(sys.argv[1])
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {sys.argv[1]}")
    try:
        verdict = run_install(evidence_dir, sys.argv[2], run_argv)
    except ValueError as exc:
        _fail(f"error: {exc}")
    sys.stdout.write(json.dumps(verdict) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
