#!/usr/bin/env python3
"""Suppress pre-existing findings: fingerprint-based baseline comparison.

Fingerprint strategy: (file, category, cwe, hash(normalized_evidence))
  - Normalized evidence: collapse whitespace, remove line offsets (digits-only sequences)
  - Never includes line number (survives refactoring)

Usage:
    python3 baseline.py <findings_current.json> --baseline=<findings_baseline.json>

Output: JSON with {new_findings: [...], suppressed: {...}}.

Exit codes:
    0 - baseline processed
    1 - missing/invalid input
    2 - fatal error
"""

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


def _normalize_evidence(evidence: str) -> str:
    """Normalize evidence string for fingerprinting.

    - Collapse multiple whitespace into single space
    - Remove sequences of pure digits (line offsets, addresses) but not hex
    - Strip and lowercase
    """
    text = str(evidence).strip()
    text = re.sub(r'\s+', ' ', text)
    # Remove pure digit sequences but keep alphanumeric (for hex addresses)
    text = re.sub(r'\b\d+\b', '', text)
    return text.lower()


def _fingerprint(finding: dict[str, Any]) -> str:
    """Fingerprint a finding as (file, category, cwe, evidence_hash).

    Returns hex digest of SHA256 over normalized components.
    Never includes line number.
    """
    file_path = finding.get("file") or ""
    category = finding.get("category") or ""
    cwe = finding.get("cwe") or ""
    evidence = finding.get("evidence") or ""

    normalized_evidence = _normalize_evidence(evidence)
    combo = f"{file_path}|{category}|{cwe}|{normalized_evidence}"

    return hashlib.sha256(combo.encode("utf-8")).hexdigest()


def _load_findings(path: Path) -> list[dict[str, Any]]:
    """Load findings.json, return findings list. Exit 1 on error."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.stderr.write(f"error: cannot read {path}: {e}\n")
        sys.exit(1)

    findings = payload.get("findings")
    if not isinstance(findings, list):
        sys.stderr.write(f"error: 'findings' must be a list in {path}\n")
        sys.exit(1)

    return findings


def suppress_by_baseline(current: list[dict[str, Any]], baseline: list[dict[str, Any]]) -> dict[str, Any]:
    """Filter current findings, keeping only those not in baseline.

    Returns: {
        new_findings: [...],
        suppressed: {id: <id>, count: <count>, fingerprints: [<fp>, ...]}
    }
    """
    baseline_fps = {_fingerprint(f) for f in baseline}

    new = []
    suppressed_fps = []
    for finding in current:
        fp = _fingerprint(finding)
        if fp in baseline_fps:
            suppressed_fps.append(fp)
        else:
            new.append(finding)

    return {
        "new_findings": new,
        "suppressed": {
            "count": len(suppressed_fps),
            "fingerprints": sorted(set(suppressed_fps)),
        },
    }


def main() -> None:
    """Entry point: load findings, apply baseline, print JSON, set exit code."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: baseline.py <findings_current.json> --baseline=<findings_baseline.json>\n")
        sys.exit(1)

    current_path = Path(sys.argv[1]).resolve()
    if not current_path.is_file():
        sys.stderr.write(f"error: not a file: {current_path}\n")
        sys.exit(1)

    baseline_path = None
    for arg in sys.argv[2:]:
        if arg.startswith("--baseline="):
            baseline_path = Path(arg[11:]).resolve()
            break

    if not baseline_path:
        sys.stderr.write("error: --baseline=<path> required\n")
        sys.exit(1)

    if not baseline_path.is_file():
        sys.stderr.write(f"error: baseline not found: {baseline_path}\n")
        sys.exit(1)

    try:
        current_findings = _load_findings(current_path)
        baseline_findings = _load_findings(baseline_path)

        result = suppress_by_baseline(current_findings, baseline_findings)
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
        sys.exit(0)
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write(f"fatal: {e}\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
