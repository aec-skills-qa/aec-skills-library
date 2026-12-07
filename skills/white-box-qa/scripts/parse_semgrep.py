#!/usr/bin/env python3
"""Summarize a semgrep --json report for White-Box QA v1 (B3/L2).

semgrep must be run with ``--json --output <file>`` — never ``2>&1`` into the
JSON, which corrupts the report with progress text on stderr. This script reads
that pure-JSON report and prints a deterministic summary: results count, error
count, the ``errors[]`` entries (so F4 can raise ``source=semgrep-error``
findings) and a ``limitation`` when semgrep reported errors or the report is
absent/unreadable. Never an error itself — always exits 0 with a JSON summary,
so F3 degrades cleanly (cf. normalize_coverage.py).

Usage:
    python3 parse_semgrep.py <semgrep.json>
"""

import json
import sys
from pathlib import Path
from typing import Optional

# Stable, human-useful fields kept from each semgrep error entry.
ERROR_FIELDS = ("level", "type", "rule_id", "message", "path")


def _compact_error(error: dict) -> dict:
    """Keep only the stable fields of a semgrep error entry."""
    return {field: error[field] for field in ERROR_FIELDS if field in error}


def _extract_cwe(result: dict) -> Optional[str]:
    """Extract CWE from result.extra.metadata.cwe (list or string); None if absent.

    semgrep rules may carry cwe as a string ("CWE-89") or as a list
    (["CWE-89", "CWE-564"]). Normalise to the first entry as a string.
    """
    cwe_raw = result.get("extra", {}).get("metadata", {}).get("cwe")
    if isinstance(cwe_raw, list) and cwe_raw:
        return str(cwe_raw[0])
    if isinstance(cwe_raw, str) and cwe_raw:
        return cwe_raw
    return None


def _compact_result(result: dict) -> dict:
    """Extract stable fields + cwe from a semgrep result entry (CA-57)."""
    entry: dict = {}
    for field in ("check_id", "path", "message"):
        if field in result:
            entry[field] = result[field]
    entry["cwe"] = _extract_cwe(result)
    return entry


def _summary(results_count: int, errors: list, limitation, results: list, has_cwe_data: bool) -> dict:
    """Assemble the fixed-shape summary dict."""
    return {
        "results_count": results_count,
        "errors_count": len(errors),
        "errors": errors,
        "results": results,
        "has_cwe_data": has_cwe_data,
        "limitation": limitation,
    }


def summarize(path: Path) -> dict:
    """Build the summary from a semgrep JSON report, robust to absence/corruption."""
    if not path.is_file():
        return _summary(0, [], "semgrep report absent; SAST not captured", [], False)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _summary(0, [], "semgrep report unreadable; rerun with --json --output (no 2>&1)", [], False)
    if not isinstance(report, dict):
        return _summary(0, [], "semgrep report not a JSON object; SAST inconclusive", [], False)
    raw_results = report.get("results")
    raw_errors = report.get("errors")
    compact_results = (
        [_compact_result(r) for r in raw_results if isinstance(r, dict)]
        if isinstance(raw_results, list) else []
    )
    results_count = len(compact_results)
    has_cwe_data = any(r["cwe"] is not None for r in compact_results)
    errors = ([_compact_error(e) for e in raw_errors if isinstance(e, dict)]
              if isinstance(raw_errors, list) else [])
    limitation = (f"semgrep reported {len(errors)} error(s); results may be incomplete"
                  if errors else None)
    return _summary(results_count, errors, limitation, compact_results, has_cwe_data)


def main() -> None:
    """Entry point: read the report path, print the JSON summary, exit 0."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: parse_semgrep.py <semgrep.json>\n")
        sys.exit(1)
    summary = summarize(Path(sys.argv[1]))
    sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
