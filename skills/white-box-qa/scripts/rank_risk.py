#!/usr/bin/env python3
"""Rank functions by untested complexity (PR-3): coverage.json × complexity.json.

Neither number means much alone. A function with CCN 40 that is fully covered is
fine. A function at 0% coverage with CCN 1 is a getter. The one that hurts is
**complex and untested**, and that is what this ranks:

    risk = ccn × (fraction of the function's lines never executed)

The output (``hotspots.json``) is the work queue every later phase consumes: F3.6
generates tests for the top of it, and the report explains *why* a coverage number
is or is not acceptable.

Read-only, always exits 0 on a valid invocation.

Usage:
    python3 rank_risk.py <coverage.json> <complexity.json>
"""

import json
import sys
from pathlib import Path
from typing import Optional


def _coverage_by_file(coverage: dict) -> dict[str, dict]:
    """Index the per-file coverage detail (PR-0) by path."""
    files = coverage.get("files") or []
    return {f["path"]: f for f in files if isinstance(f, dict) and f.get("path")}


def _in_range(lines: Optional[list], start: int, end: int) -> Optional[list[int]]:
    """The subset of lines inside [start, end]; None propagates "unknown"."""
    if lines is None:
        return None
    return [n for n in lines if start <= n <= end]


def _uncovered_ratio(entry: dict, fn: dict) -> tuple[Optional[float], str]:
    """Fraction of the function never executed, plus how we know it.

    Three bases, and the report must be able to tell them apart:

    - ``line-detail``  — we counted the function's own missed lines. Trustworthy.
    - ``file-pct``     — the format gave no per-line data (Istanbul json-summary),
      so the whole file's percentage stands in for the function. Coarse.
    - ``absent-from-coverage-report`` — handled by the caller, not here.
    """
    missed = _in_range(entry.get("missed_lines"), fn["start_line"], fn["end_line"])
    if missed is not None:
        span = max(fn["nloc"], 1)
        return min(len(missed) / span, 1.0), "line-detail"
    pct = entry.get("lines_pct")
    if pct is None:
        return None, "file-pct"
    return max(0.0, 1.0 - pct / 100), "file-pct"


def _hotspot(fn: dict, entry: dict) -> dict:
    """One ranked function, carrying the evidence F3.6 needs to target it."""
    ratio, basis = _uncovered_ratio(entry, fn)
    start, end = fn["start_line"], fn["end_line"]
    return {
        **fn,
        "coverage_pct": entry.get("lines_pct"),
        "uncovered_lines": _in_range(entry.get("missed_lines"), start, end),
        "uncovered_branch_lines": _in_range(entry.get("partial_branch_lines"), start, end),
        "uncovered_ratio": None if ratio is None else round(ratio, 4),
        "risk": None if ratio is None else round(fn["ccn"] * ratio, 2),
        "basis": basis,
    }


def build_hotspots(coverage: dict, complexity: dict) -> dict:
    """Join complexity with coverage and rank by risk, most dangerous first."""
    by_file = _coverage_by_file(coverage)
    ranked, orphans = [], []
    for fn in complexity.get("functions") or []:
        entry = by_file.get(fn["file"])
        if entry is None:
            orphans.append(fn)
            continue
        ranked.append(_hotspot(fn, entry))
    ranked.sort(key=lambda h: (h["risk"] is None, -(h["risk"] or 0), h["file"]))
    return {
        "hotspots": ranked,
        "not_in_coverage_report": _orphan_summary(orphans),
        "limitation": _limitation(by_file, complexity),
    }


def _orphan_summary(orphans: list[dict]) -> dict:
    """Functions whose file never appeared in the coverage report.

    This is NOT the same as 0% coverage, and must not be silently ranked as such:
    Istanbul only reports files a test actually imported, so an absent file may be
    entirely untested — or may simply be excluded by config. It is a **candidate**
    the agent has to confirm by reading, exactly like a Grep hit in F3.5.
    """
    return {
        "functions": len(orphans),
        "files": sorted({fn["file"] for fn in orphans}),
        "note": (
            "arquivo ausente do relatório de cobertura. Pode significar 0% (nenhum "
            "teste o importou) ou exclusão por config — confirme lendo antes de "
            "tratar como achado."
        ),
    }


def _limitation(by_file: dict, complexity: dict) -> Optional[str]:
    """The single honest sentence about what this ranking could not see."""
    if not complexity.get("functions"):
        return "no complexity data — install lizard or record the limitation"
    if not by_file:
        return "no per-file coverage detail — ranking impossible, only complexity known"
    return None


def _load(path: str) -> dict:
    """Read a JSON artifact, failing loudly: a wrong path must not rank as empty."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read {path}: {exc}\n")
        sys.exit(1)


def main() -> None:
    """Entry point: coverage.json + complexity.json → hotspots.json on stdout."""
    if len(sys.argv) < 3:
        sys.stderr.write("usage: rank_risk.py <coverage.json> <complexity.json>\n")
        sys.exit(1)
    result = build_hotspots(_load(sys.argv[1]), _load(sys.argv[2]))
    sys.stdout.write(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
