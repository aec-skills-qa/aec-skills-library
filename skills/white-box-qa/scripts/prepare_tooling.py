#!/usr/bin/env python3
"""Prepare a Node project's tooling (populate node_modules) for White-Box QA v2.

A white-box assessment should not silently give up on jest/eslint/tsc/npm audit
just because ``node_modules`` is absent. This is the ONLY sanctioned path to
restore the project's declared dependencies so those verifiers become runnable —
the same ADR-0044 discipline as ``install_tools.py``, but for the project's own
deps rather than a single added verifier:

- Command is HARDCODED from the project state, never user-injected: ``npm ci
  --ignore-scripts`` when a lockfile is present (installs exactly from the
  lockfile and never modifies it), otherwise ``npm install --ignore-scripts``
  (creates ``package-lock.json`` when absent — it does NOT modify an existing
  lockfile, since ci is used then).
- ``--ignore-scripts`` by default: the analyzed project's ``preinstall``/
  ``install``/``postinstall`` lifecycle hooks (and its dependencies' hooks) can
  run ARBITRARY code during a plain install. For an audit tool that is the wrong
  default, so prepare disables them. A project that legitimately needs lifecycle
  scripts (native builds, etc.) requires a SECOND explicit gate — see the
  references; this script never runs them on its own.
- Local only: runs with the project as cwd, ``shell=False`` on an argv list, so
  pipe-to-shell is impossible. Never global/sudo/-g/--user.
- Time-bounded: a hung pip/registry/proxy/lock can never block forever — prepare
  is capped at ``PREPARE_TIMEOUT`` and audit at ``AUDIT_TIMEOUT``; a timeout maps
  to exit ``124`` (a prepare timeout → ``limitation``, an audit timeout →
  ``prepared`` with ``audit.unavailable``).
- Never touches the project's SOURCE or CONFIG; the only project mutation is the
  declared ``writes_to`` (``node_modules/`` and, for a fresh install, the created
  ``package-lock.json``).
- Two hard pre-conditions, read from ``evidence/<ts>/``: ``f2_gate`` APPROVED and
  the prepare command present verbatim in the approved ``plan_commands.json``.
- After a successful prepare it runs ``npm audit --json``; the vulnerability
  counts are SURFACED (a vuln in the project's own deps is a finding to verify,
  not a reason to undo the prepare). Each step writes its stdout/stderr to
  ``logs/`` (npm-audit.json is the F4 evidence) and is appended to
  ``exec_log.jsonl`` (phase F3, status executed, real exit_code, stdout/stderr
  paths). A failed prepare degrades to a recorded ``limitation``.

The subprocess runner and the clock are injected so tests touch no network and
no wall clock. Anything off this contract refuses before any process starts.

Usage:
    python3 prepare_tooling.py <evidence_dir> --plan   # read-only: the decision
    python3 prepare_tooling.py <evidence_dir>          # execute (gated)

Exit codes:
    0 - verdict on stdout: {"status": "prepared"|"skipped"|"blocked"|"limitation"}
    1 - bad args / invalid evidence_dir (reason on stderr)
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from _evidence_paths import validate_evidence_dir
from _safe_runner import (RunResult, TIMEOUT_EXIT_CODE, platform_name,
                          resolve_executable, run_argv)

# npm lockfiles that make ``npm ci`` valid (it never mutates them).
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json")

IGNORE_SCRIPTS = "--ignore-scripts"

PREPARE_TIMEOUT = 600
AUDIT_TIMEOUT = 300

FORBIDDEN_TOKENS = frozenset({"-g", "--global", "--user", "sudo",
                              "|", ">", "<", "&", ";", "`", "$("})

AUDIT_ARGV = ("npm", "audit", "--json")

# The real runner is the shared, Windows-safe one; injected in tests as a fake.
Runner = Callable[[list, Path, int], RunResult]
Clock = Callable[[], str]


def _now() -> str:
    """UTC ISO-8601 timestamp for an exec_log entry."""
    return datetime.now(timezone.utc).isoformat()


def _has_lockfile(project: Path) -> bool:
    """Whether the project carries an npm lockfile (so ``npm ci`` is valid)."""
    return any((project / name).is_file() for name in LOCKFILES)


def decide_prepare(project: Path) -> dict:
    """Read-only: whether tooling prep is needed and the exact command to run.

    ``npm ci`` when a lockfile exists (never modifies it); ``npm install`` only
    when none exists (creates ``package-lock.json``, modifies nothing). Both carry
    ``--ignore-scripts``. No ``package.json`` or an already-populated
    ``node_modules`` -> not needed.

    Example:
        >>> decide_prepare(Path("/proj"))["command"]
        'npm ci --ignore-scripts'
    """
    if (project / "node_modules").is_dir():
        return {"needed": False, "command": None, "writes_to": [],
                "reason": "node_modules já presente — nada a preparar"}
    if not (project / "package.json").is_file():
        return {"needed": False, "command": None, "writes_to": [],
                "reason": "sem package.json — não é projeto Node a preparar"}
    if _has_lockfile(project):
        return {"needed": True, "command": f"npm ci {IGNORE_SCRIPTS}",
                "writes_to": ["node_modules/"],
                "reason": "lockfile presente → npm ci (instala do lockfile, não o modifica)"}
    return {"needed": True, "command": f"npm install {IGNORE_SCRIPTS}",
            "writes_to": ["node_modules/", "package-lock.json"],
            "reason": "sem lockfile → npm install (cria package-lock.json; não modifica source/config)"}


def _read_json(path: Path) -> Optional[object]:
    """Parse JSON at path; None when absent or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _gate(evidence_dir: Path, command: str) -> Optional[str]:
    """Return a block reason, or None when both F2 pre-conditions are satisfied."""
    metadata = _read_json(evidence_dir / "metadata.json") or {}
    if metadata.get("f2_gate") != "APPROVED":
        return "f2_gate not APPROVED"
    planned = {e.get("command") for e in _read_json(evidence_dir / "plan_commands.json") or []}
    if command not in planned:
        return "prepare command not in approved plan_commands.json"
    return None


def _audit_summary(audit: RunResult) -> dict:
    """npm-audit vulnerability counts, or ``unavailable`` (with reason) on failure.

    A timed-out or non-JSON audit is surfaced as ``{"unavailable": True, ...}`` —
    never silently zeroed.
    """
    if audit.returncode == TIMEOUT_EXIT_CODE:
        return {"unavailable": True, "reason": audit.stderr.strip() or "timeout"}
    try:
        data = json.loads(audit.stdout)
    except ValueError:
        return {"unavailable": True, "reason": "saída de npm audit não é JSON"}
    counts = data.get("metadata", {}).get("vulnerabilities", {})
    if not isinstance(counts, dict):
        return {"unavailable": True, "reason": "schema de npm audit inesperado"}
    return {"high": counts.get("high", 0), "critical": counts.get("critical", 0),
            "total": counts.get("total", 0)}


def _write_logs(evidence_dir: Path, basename: str, result: RunResult,
                json_stdout: bool) -> dict:
    """Persist a run's stdout/stderr under ``logs/`` and return their rel paths.

    A prepare's stdout is a plain log; an audit's stdout IS the F4 evidence
    artifact (``logs/npm-audit.json``). Keeping logs on disk explains a failure
    without spilling large output into the report context.
    """
    logs = evidence_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    out_name = f"{basename}.json" if json_stdout else f"{basename}.stdout.log"
    (logs / out_name).write_text(result.stdout, encoding="utf-8")
    (logs / f"{basename}.stderr.log").write_text(result.stderr, encoding="utf-8")
    return {"stdout_path": f"logs/{out_name}", "stderr_path": f"logs/{basename}.stderr.log"}


def _log_exec(evidence_dir: Path, command: str, started: str, finished: str,
              exit_code: int, writes_to: list, paths: dict) -> None:
    """Append one executed F3 entry to exec_log.jsonl (append-only ledger)."""
    exe = command.split()[0]
    entry = {"phase": "F3", "command": command, "started_at": started,
             "finished_at": finished, "status": "executed", "exit_code": exit_code,
             "writes_to": writes_to,
             "original_executable": exe,
             "resolved_executable": resolve_executable(exe),
             "platform": platform_name(),
             "stdout_path": paths["stdout_path"], "stderr_path": paths["stderr_path"]}
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    with (evidence_dir / "exec_log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _forbidden(command: str) -> Optional[str]:
    """Return a forbidden token found in the command, or None when clean."""
    bad = FORBIDDEN_TOKENS & set(command.split())
    return sorted(bad)[0] if bad else None


def _fail_reason(result: RunResult) -> str:
    """Limitation reason for a failed prepare (timeout spelled out)."""
    if result.returncode == TIMEOUT_EXIT_CODE:
        detail = result.stderr.strip() or f"timeout ({PREPARE_TIMEOUT}s)"
        return (f"prepare excedeu o timeout: {detail} — node_modules não restaurado; "
                "jest/eslint/tsc/audit ficam como limitação")
    return (f"prepare failed (exit {result.returncode}) — node_modules não restaurado; "
            "jest/eslint/tsc/audit ficam como limitação")


def run_prepare(evidence_dir: Path, run: Runner = run_argv,
                now: Clock = _now) -> dict:
    """Decide, gate, prepare, audit, and log — the full sanctioned flow.

    Never raises for an operational outcome; returns a verdict dict:
    skipped | blocked | limitation | prepared. Prepare and audit are each
    time-bounded, write their logs to ``logs/``, and are recorded in
    exec_log.jsonl with their real exit_code (124 on timeout).
    """
    project = evidence_dir.parent.parent
    decision = decide_prepare(project)
    if not decision["needed"]:
        return {"status": "skipped", "reason": decision["reason"]}
    command = decision["command"]
    bad = _forbidden(command)
    if bad is not None:
        return {"status": "blocked", "reason": f"forbidden token in prepare command: {bad}"}
    block = _gate(evidence_dir, command)
    if block is not None:
        return {"status": "blocked", "command": command, "reason": block}

    started = now()
    result = run(command.split(), project, PREPARE_TIMEOUT)
    paths = _write_logs(evidence_dir, "npm-prepare", result, json_stdout=False)
    _log_exec(evidence_dir, command, started, now(), result.returncode,
              decision["writes_to"], paths)
    if result.returncode != 0:
        return {"status": "limitation", "command": command, "reason": _fail_reason(result)}

    audit_started = now()
    audit = run(list(AUDIT_ARGV), project, AUDIT_TIMEOUT)
    audit_paths = _write_logs(evidence_dir, "npm-audit", audit, json_stdout=True)
    _log_exec(evidence_dir, " ".join(AUDIT_ARGV), audit_started, now(),
              audit.returncode, [], audit_paths)
    return {"status": "prepared", "command": command,
            "writes_to": decision["writes_to"], "audit": _audit_summary(audit)}


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def main() -> None:
    """Entry point: ``--plan`` prints the read-only decision; else execute (gated)."""
    args = sys.argv[1:]
    if not args:
        _fail("usage: prepare_tooling.py <evidence_dir> [--plan]")
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {args[0]}")
    if "--plan" in args[1:]:
        sys.stdout.write(json.dumps(decide_prepare(evidence_dir.parent.parent)) + "\n")
        sys.exit(0)
    sys.stdout.write(json.dumps(run_prepare(evidence_dir)) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
