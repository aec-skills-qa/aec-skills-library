#!/usr/bin/env python3
"""Validate that an evidence dir carries its canonical artifacts (F1 inventory).

``inventory/inventory.md`` is the canonical F1 artifact. A ``summary.md`` may exist
as an auxiliary/derived file but never substitutes the canonical name. This guards
against the silent ``inventory/summary.md`` divergence seen in a real run.

Usage:
    python3 validate_evidence_artifacts.py <evidence_dir>

Exit codes:
    0 - all required artifacts present
    1 - a required artifact is missing (names on stderr) / bad evidence dir
"""

import sys
from pathlib import Path

from _evidence_paths import validate_evidence_dir

# Canonical artifacts every completed evidence dir must carry (relative paths).
REQUIRED_ARTIFACTS = ("inventory/inventory.md",)


def missing_artifacts(evidence_dir: Path) -> list[str]:
    """Required artifacts absent from ``evidence_dir`` (empty list when complete)."""
    return [rel for rel in REQUIRED_ARTIFACTS if not (evidence_dir / rel).is_file()]


def main() -> None:
    """Entry point: print missing canonical artifacts and exit 1 if any."""
    if len(sys.argv) != 2:
        sys.stderr.write("usage: validate_evidence_artifacts.py <evidence_dir>\n")
        sys.exit(1)
    evidence_dir = validate_evidence_dir(sys.argv[1])
    if evidence_dir is None:
        sys.stderr.write(f"error: not an evidence/<ts>/ directory: {sys.argv[1]}\n")
        sys.exit(1)
    missing = missing_artifacts(evidence_dir)
    if missing:
        sys.stderr.write(f"error: missing canonical artifacts: {missing}\n")
        sys.exit(1)
    sys.stdout.write('{"valid": true}\n')
    sys.exit(0)


if __name__ == "__main__":
    main()
