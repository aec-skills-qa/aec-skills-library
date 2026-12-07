#!/usr/bin/env python3
"""Normalize a coverage report into a uniform descriptor for White-Box QA v1.

Finds a stack-specific coverage report in the project root (parent of
evidence/), extracts coverage_pct + line counts. Always exits 0: a missing
report is a documented limitation, not an error. Per-format parsers and
hardening tables live in ``_coverage_parsers``; this module keeps report
discovery, the descriptor shape and the CLI.

Usage: python3 normalize_coverage.py <evidence_dir> <stack>
"""

import json
import sys
from pathlib import Path
from typing import Optional

import _coverage_parsers as parsers


def _find_report(project_root: Path, stack: str) -> Optional[Path]:
    """Return the first existing coverage report for the stack, if any.

    Tries the canonical project-root locations first, then falls back to a
    bounded glob under coverage/ for runners that nest the report one level
    deep (Angular/Karma: coverage/<project>/lcov.info).
    """
    names = parsers.COVERAGE_FILES.get(stack, [])
    direct = next(
        (project_root / n for n in names if (project_root / n).exists()),
        None,
    )
    if direct is not None:
        return direct
    return parsers._find_nested(project_root, names)


def _descriptor(
    stack: str, parsed: Optional[dict], source: Optional[str], limitation: Optional[str]
) -> dict[str, object]:
    """Build the uniform coverage descriptor (null fields when parsed is None).

    branches_pct and functions_pct are additive (CA-57): absent from the source
    report → null; never breaks existing consumers that only read coverage_pct.

    ``files`` (PR-0) carries the per-file/per-line detail every consumer that has
    to *act* on coverage needs — rank_risk, coverage_findings, F3.6. An empty list
    means "no per-file data in this report", and consumers must treat it as
    unknown, not as "no gaps".
    """
    base = parsed or {
        "coverage_pct": None, "lines_covered": None, "lines_total": None,
        "branches_pct": None, "functions_pct": None,
    }
    # Ensure the new keys are always present even when the parser didn't emit them.
    base.setdefault("branches_pct", None)
    base.setdefault("functions_pct", None)
    base.setdefault("files", [])
    return {**base, "source_file": source, "stack": stack, "limitation": limitation}


def build_result(evidence_dir: Path, stack: str) -> dict[str, object]:
    """Build the normalized coverage descriptor for the stack."""
    report = _find_report(evidence_dir.parent.parent, stack)
    if report is None:
        return _descriptor(stack, None, None, "no coverage report found")
    parsed = parsers._extract(report)
    if parsed is None:
        return _descriptor(stack, None, str(report), f"not parseable: {report.name}")
    return _descriptor(stack, parsed, str(report), None)


def main() -> None:
    """Entry point: validate args, normalize coverage, print JSON."""
    if len(sys.argv) < 3:
        sys.stderr.write("usage: normalize_coverage.py <evidence_dir> <stack>\n")
        sys.exit(1)
    evidence_dir = Path(sys.argv[1]).resolve()
    if not evidence_dir.is_dir():
        sys.stderr.write(f"error: not a directory: {evidence_dir}\n")
        sys.exit(1)
    result = build_result(evidence_dir, sys.argv[2])
    sys.stdout.write(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
