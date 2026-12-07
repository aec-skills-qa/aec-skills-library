#!/usr/bin/env python3
"""Write the execution-level artifacts manifest for a White-Box QA run.

``evidence/<ts>/artifacts_manifest.json`` is the general execution contract: one
entry per produced artifact with a ``sha256`` recomputed AFTER the file's final
write. PR-B's ``validate_pdf_output.py`` uses these hashes to detect a stale PDF
or an out-of-pipeline overwrite. This is distinct from the capture manifest under
``artifacts/`` written by ``capture_artifacts.py``.

Usage (as a library):
    from write_manifest import write_manifest
    write_manifest(evidence_dir)
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

# (relpath, produced_by, phase) for every artifact a completed run may carry.
KNOWN_ARTIFACTS = (
    ("metadata.json", "init_evidence_dir.py", "F0"),
    ("inventory/inventory.md", "write_evidence.py", "F1"),
    ("plan.md", "write_evidence.py", "F2"),
    ("plan_commands.json", "write_evidence.py", "F2"),
    ("exec_log.jsonl", "append_exec_log.py", "F3"),
    ("coverage.json", "write_evidence.py", "F3"),
    ("logs/npm-audit.json", "prepare_tooling.py", "F3"),
    ("findings.json", "write_findings.py", "F4"),
    ("report.md", "write_evidence.py", "F5"),
    ("redaction_report.json", "redact_secrets.py", "F6"),
    ("report-technical.pdf", "build_pdf_report.py", "F6"),
    ("report-management.pdf", "build_pdf_report.py", "F6"),
)


def _utcnow() -> str:
    """UTC ISO-8601 timestamp for a manifest entry."""
    return datetime.now(timezone.utc).isoformat()


def entry_for(evidence_dir: Path, relpath: str, produced_by: str, phase: str,
              now: Callable[[], str]) -> dict:
    """Manifest entry with sha256 + size recomputed from the file on disk."""
    path = evidence_dir / relpath
    data = path.read_bytes()
    return {"artifact": relpath, "produced_by": produced_by, "phase": phase,
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
            "generated_at": now(), "status": "generated"}


def write_manifest(evidence_dir: Path, now: Callable[[], str] = _utcnow) -> Path:
    """Write artifacts_manifest.json for every KNOWN artifact present on disk."""
    artifacts = [entry_for(evidence_dir, rel, by, phase, now)
                 for rel, by, phase in KNOWN_ARTIFACTS
                 if (evidence_dir / rel).is_file()]
    out = evidence_dir / "artifacts_manifest.json"
    out.write_text(json.dumps({"artifacts": artifacts}, indent=2) + "\n",
                   encoding="utf-8")
    return out
