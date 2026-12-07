#!/usr/bin/env python3
"""Write a sanctioned text/JSON artifact into evidence/<ts>/ for White-Box QA v1.

The agent has no Write/Edit tool. This is the sanctioned writer for the
free-form evidence artifacts (plan, plan_commands sidecar, report, the
normalized coverage.json snapshot, inventory).
It refuses anything outside an allowlist of relpaths and routes the
schema/append-sensitive artifacts to their dedicated scripts instead:
metadata.json → update_metadata.py, findings.json → write_findings.py,
exec_log.jsonl → append_exec_log.py, artifacts/ → capture_artifacts.py,
redaction_report.json → redact_secrets.py.

Usage:
    python3 write_evidence.py <evidence_dir> <relpath> --content-file <src>

Exit: 0 written (JSON summary on stdout); 1 on bad path/relpath/args.
"""

import json
import sys
from pathlib import Path

from _evidence_paths import resolve_evidence_relpath, validate_evidence_dir

ALLOWED_EXACT = {"plan.md", "plan_commands.json", "report.md", "coverage.json",
                 "thresholds.json",
                 # PR-3/PR-5: derived analysis artifacts the later phases consume.
                 "complexity.json", "hotspots.json", "mutation.json",
                 # F3.8/F3.9: dependency audit and logic-validation artifacts.
                 "dependency_audit.json", "logic_context.json",
                 "rules_catalog.json", "logic_validation.json"}
ALLOWED_PREFIX = ("inventory/",)
# Artifacts with a dedicated writer. workspace.json (PR-1) records the branch and
# the original HEAD — the only record of how to put the repo back. It must never be
# writable through the generic path, or a bad write loses the way home.
RESERVED = {"metadata.json", "findings.json", "redaction_report.json", "exec_log.jsonl",
            "workspace.json"}


def _is_allowed(relpath: str) -> bool:
    """True only for allowlisted relpaths; reserved/dedicated artifacts rejected."""
    norm = relpath.replace("\\", "/")
    if norm in RESERVED or norm.startswith("artifacts/"):
        return False
    return norm in ALLOWED_EXACT or any(norm.startswith(p) for p in ALLOWED_PREFIX)


def _fail(message: str) -> None:
    """Write an error to stderr and exit 1."""
    sys.stderr.write(message + "\n")
    sys.exit(1)


def main() -> None:
    """Entry point: validate evidence dir + relpath allowlist, write content."""
    args = sys.argv[1:]
    if len(args) != 4 or args[2] != "--content-file":
        _fail("usage: write_evidence.py <evidence_dir> <relpath> --content-file <src>")
    evidence_dir = validate_evidence_dir(args[0])
    if evidence_dir is None:
        _fail(f"error: not an evidence/<ts>/ directory: {args[0]}")
    relpath = args[1]
    if not _is_allowed(relpath):
        _fail(f"error: relpath not allowed: {relpath} (use the dedicated script)")
    target = resolve_evidence_relpath(evidence_dir, relpath)
    if target is None:
        _fail(f"error: relpath escapes evidence dir: {relpath}")
    src = Path(args[3])
    if not src.is_file():
        _fail(f"error: content file not found: {args[3]}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    sys.stdout.write(json.dumps({"written": str(target), "relpath": relpath}) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
