#!/usr/bin/env python3
"""Initialize an isolated evidence directory for White-Box QA Assessment v1.

Creates <project>/evidence/<YYYYMMDD-HHMMSS>/ pre-populated with the canonical
artifact skeletons (metadata.json, inventory/, logs/, plan.md, exec_log.jsonl,
findings.json, report.md, redaction_report.json). report.pdf is deliberately
NOT created here: the PDF is always a derived artifact produced in F6.

Usage:
    python3 init_evidence_dir.py <project_path>

Exit codes:
    0 - evidence dir created (JSON on stdout)
    1 - failure (reason on stderr)
"""

import json
import os
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

PLAN_PLACEHOLDER = "# Plan\n\n*Aguardando geração em F2.*\n"
REPORT_PLACEHOLDER = (
    "# White-Box QA Assessment v1\n\n*Aguardando geração em F5.*\n"
)


def _git_value(project: Path, *args: str) -> Optional[str]:
    """Run a read-only git command in project, returning stripped stdout."""
    try:
        result = subprocess.run(
            ["git", "-C", str(project), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def _safe_os_descriptor() -> str:
    """Compose an OS descriptor without ever calling platform.uname().

    On Windows/Python 3.12+ every platform.uname()-backed call (system, release,
    version, machine — each is `return uname().X`) funnels through win32_ver() /
    _get_machine_win32(), which issue a WMI query (platform._wmi_query) that can
    hang F0 before any gate. Use only WMI-free primitives: sys.getwindowsversion()
    (a GetVersionEx syscall) plus PROCESSOR_ARCHITECTURE on Windows; os.uname()
    (POSIX-only, no WMI) elsewhere.
    """
    if sys.platform == "win32":
        version = sys.getwindowsversion()
        arch = os.environ.get("PROCESSOR_ARCHITECTURE", "")
        parts = ("Windows", f"{version.major}.{version.minor}.{version.build}", arch)
    else:
        info = os.uname()  # POSIX-only; never invokes WMI
        parts = (info.sysname, info.release, info.machine)
    return " ".join(part for part in parts if part)


def _build_metadata(project: Path, timestamp: str) -> dict[str, object]:
    """Assemble the metadata.json content for the evidence dir."""
    return {
        "project_path": str(project),
        "timestamp": timestamp,
        "branch": _git_value(project, "rev-parse", "--abbrev-ref", "HEAD"),
        "commit": _git_value(project, "rev-parse", "--short", "HEAD"),
        "commit_full": _git_value(project, "rev-parse", "HEAD"),
        "environment": {
            "python": platform.python_version(),
            "os": _safe_os_descriptor(),
            "cwd": str(Path.cwd()),
        },
        "stack": None,
        "scope": None,
        "phase": "F0-initialized",
        "f2_gate": "PENDING",
    }


def _write_json(path: Path, payload: object) -> None:
    """Write payload as UTF-8 JSON (no BOM) to path."""
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _populate(evidence_dir: Path, project: Path, timestamp: str) -> None:
    """Create the canonical artifact skeletons inside evidence_dir."""
    (evidence_dir / "inventory").mkdir(parents=True, exist_ok=True)
    # logs/ is canonical (CA-51): tool-native SAST/test capture (semgrep.json,
    # *.stderr.log) writes here in F3 — pre-create so --output never hits a gap.
    (evidence_dir / "logs").mkdir(parents=True, exist_ok=True)
    _write_json(evidence_dir / "metadata.json", _build_metadata(project, timestamp))
    (evidence_dir / "plan.md").write_text(PLAN_PLACEHOLDER, encoding="utf-8")
    (evidence_dir / "exec_log.jsonl").write_text("", encoding="utf-8")
    _write_json(
        evidence_dir / "findings.json", {"findings": [], "generated_at": None}
    )
    (evidence_dir / "report.md").write_text(REPORT_PLACEHOLDER, encoding="utf-8")
    _write_json(
        evidence_dir / "redaction_report.json",
        {
            "redacted_fields": [],
            "patterns_matched": [],
            "safe_to_export": None,
            "generated_at": None,
        },
    )


def main() -> None:
    """Entry point: validate args, create and populate the evidence dir."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: init_evidence_dir.py <project_path>\n")
        sys.exit(1)
    project = Path(sys.argv[1]).resolve()
    if not project.is_dir():
        sys.stderr.write(f"error: not a directory: {project}\n")
        sys.exit(1)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    evidence_dir = project / "evidence" / timestamp
    try:
        evidence_dir.mkdir(parents=True, exist_ok=False)
        _populate(evidence_dir, project, timestamp)
    except OSError as exc:
        sys.stderr.write(f"error: failed to create evidence dir: {exc}\n")
        sys.exit(1)
    sys.stdout.write(
        json.dumps({"evidence_dir": str(evidence_dir), "timestamp": timestamp}) + "\n"
    )
    sys.exit(0)


if __name__ == "__main__":
    main()
