#!/usr/bin/env python3
"""Append one JSON line to evidence/<ts>/exec_log.jsonl for White-Box QA v1.

Dedicated (not write_evidence.py) because exec_log.jsonl is append-only: each
executed F3 command adds one compact JSON object on its own line. This script
opens the file in append mode and NEVER truncates an existing log. The entry
must be a JSON object carrying at least the required F3 protocol keys.

Usage:
    python3 append_exec_log.py <evidence_dir> --entry-file <entry.json>

Exit: 0 appended (JSON summary on stdout); 1 on bad path/args/JSON or a
malformed entry (missing required key / not an object).
"""

import json
import sys
from pathlib import Path

from _evidence_paths import resolve_evidence_relpath, validate_evidence_dir

# Keys every entry carries regardless of status. exit_code is validated
# separately because it is conditional on status (CA-52).
BASE_REQUIRED = ("phase", "command", "started_at")
VALID_STATUS = ("executed", "skipped", "failed_to_start")

# A subagent pass may run two ways: dispatched via Task, or executed inline by the
# main loop when the harness cannot route a named subagent (the F4 escape clause).
# Both are legitimate; recording the same command name for both is not — the ledger
# then claims a dispatch that never happened (20260721-080923 logged F3.7 as
# `wbqa-surface-mapper` for an inline pass). Agent commands must say which.
VALID_DISPATCH = ("agent", "inline")
AGENT_COMMANDS = frozenset({
    "security-auditor",
    "wbqa-code-reviewer",
    "error-diagnostician-specialist",
    "autoresearch:security",
    "wbqa-surface-mapper",
    "wbqa-evidence-validator",
    "wbqa-exploit-runner",
    "wbqa-refuter",
    "wbqa-dependency-auditor",
    "wbqa-logic-validator",
    "aec-security-audit",
})

# Um script tem exit code e stdout capturáveis: aceitar a palavra do agente ali é
# aceitar autodeclaração onde havia prova disponível. As runs 20260721-173653 e
# 20260721-135111 registraram `verify_evidence_literal.py [executed]` e o script,
# rodado de verdade, falha em 7/11 e 6/9 achados.
_SCRIPT_SUFFIX = ".py"


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def _blank(value: object) -> bool:
    """True when a field is absent-equivalent (None or empty string)."""
    return value in (None, "")


def _status_error(entry: dict) -> str | None:
    """Validate the status/exit_code contract, returning an error or None.

    status is optional; a legacy entry without it is treated as executed
    (CA-52 backward-compat). exit_code stays mandatory for executed and may
    only be null for skipped — which in turn requires a limitation. A
    failed_to_start entry must explain itself via limitation or notes.
    """
    status = entry.get("status", "executed")
    if status not in VALID_STATUS:
        return f"invalid status {status!r}; expected one of {list(VALID_STATUS)}"
    if status == "executed":
        if _blank(entry.get("exit_code")):
            return "status=executed requires a non-null exit_code"
        # finished_at is required only for an EXPLICIT executed entry; a legacy
        # entry without a status key stays valid (best-effort read compat).
        if "status" in entry and _blank(entry.get("finished_at")):
            return "status=executed requires finished_at"
    elif status == "skipped":
        if _blank(entry.get("limitation")):
            return "status=skipped requires a limitation"
    elif status == "failed_to_start":
        if _blank(entry.get("limitation")) and _blank(entry.get("notes")):
            return "status=failed_to_start requires limitation or notes"
    return None


def _dispatch_error(entry: dict) -> str | None:
    """Validate the dispatch contract for agent commands, returning an error or None.

    Only executed agent passes must declare it — a skipped pass dispatched nothing.
    """
    dispatch = entry.get("dispatch")
    if not _blank(dispatch) and dispatch not in VALID_DISPATCH:
        return f"invalid dispatch {dispatch!r}; expected one of {list(VALID_DISPATCH)}"
    if entry.get("status", "executed") != "executed":
        return None
    if entry.get("command") in AGENT_COMMANDS and _blank(dispatch):
        return (f"command {entry['command']!r} is a subagent pass and requires "
                f"dispatch: one of {list(VALID_DISPATCH)}")
    return None


def _is_script(command: str) -> bool:
    """Algum token do comando é um script .py — match por token, não substring.

    `command` guarda a linha inteira (ex.: 'build_sarif.py <dir>'); um `in` casaria
    'analyze.py.bak' ou um arg com '.pyc' no meio. Revisão da Task 2, follow-up.
    """
    return any(token.endswith(_SCRIPT_SUFFIX) for token in command.split())


def _proof_error(entry: dict, evidence_dir: Path) -> str | None:
    """Exige prova persistida para script e para subagent executados.

    Script tem stdout capturável; subagent tem saída persistível. Nas runs
    20260721-135111 e 20260721-104409 o `security-auditor` consta como executado
    com zero achados atribuídos, sem artefato e com started_at == finished_at.
    """
    if entry.get("status", "executed") != "executed":
        return None
    command = str(entry.get("command", ""))
    if _is_script(command):
        return _relpath_error(entry, evidence_dir, "stdout_path")
    if command in AGENT_COMMANDS:
        duration = _duration_error(entry)
        if duration is not None:
            return duration
        return _relpath_error(entry, evidence_dir, "artifact")
    return None


def _relpath_error(entry: dict, evidence_dir: Path, field: str) -> str | None:
    """O campo deve nomear um arquivo que existe de fato dentro do evidence dir."""
    value = entry.get(field)
    if _blank(value):
        return (f"command {entry.get('command')!r} requires {field} pointing at "
                f"its captured output inside the evidence dir")
    resolved = resolve_evidence_relpath(evidence_dir, str(value))
    if resolved is None or not resolved.is_file():
        return f"{field} {value!r} does not exist inside the evidence dir"
    return None


def _duration_error(entry: dict) -> str | None:
    """started_at igual a finished_at não descreve uma passada que aconteceu."""
    started, finished = entry.get("started_at"), entry.get("finished_at")
    if started and finished and started == finished:
        return (f"command {entry.get('command')!r} has zero duração "
                f"(started_at == finished_at): não descreve uma execução real")
    return None


def main() -> None:
    """Entry point: validate evidence dir + entry, append one JSONL line."""
    args = sys.argv[1:]
    if len(args) != 3 or args[1] != "--entry-file":
        _fail("usage: append_exec_log.py <evidence_dir> --entry-file <entry.json>")
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {args[0]}")
    src = Path(args[2])
    if not src.is_file():
        _fail(f"error: entry file not found: {args[2]}")
    try:
        entry = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _fail(f"error: invalid JSON entry: {exc}")
    if not isinstance(entry, dict):
        _fail("error: entry must be a JSON object")
    missing = [k for k in BASE_REQUIRED if _blank(entry.get(k))]
    if missing:
        _fail(f"error: entry missing required keys: {missing}")
    status_error = _status_error(entry)
    if status_error is not None:
        _fail(f"error: {status_error}")
    dispatch_error = _dispatch_error(entry)
    if dispatch_error is not None:
        _fail(f"error: {dispatch_error}")
    proof_error = _proof_error(entry, evidence_dir)
    if proof_error is not None:
        _fail(f"error: {proof_error}")
    target = evidence_dir / "exec_log.jsonl"
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    with target.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    sys.stdout.write(json.dumps({"appended": str(target), "command": entry["command"]}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
