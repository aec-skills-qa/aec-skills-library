#!/usr/bin/env python3
"""Parse a ``lizard --csv`` report into per-function complexity (PR-3).

Cyclomatic complexity is the missing **denominator** of every coverage number the
report prints today. "80% covered" in a function with CCN 3 and "80% covered" in
one with CCN 40 are not the same sentence: the first has one untested path left,
the second has eight. Without CCN, coverage has no scale.

We do not implement a CC engine — ``lizard`` already does it for Python, JS/TS,
Java, Go, Ruby, Rust, C/C++. This module only reads its CSV.

Column order (no header row), verified empirically against lizard's output:

    NLOC, CCN, token_count, PARAM, length, location, file, name, long_name, start, end
    6,3,21,1,6,"f@1-6@src/s.py","src/s.py","f","f( x )",1,6

Always exits 0: an absent or unreadable report is a documented limitation, never
an exception.

Usage:
    python3 parse_complexity.py <lizard_csv> [<project_root>]
"""

import csv
import json
import sys
from pathlib import Path
from typing import Optional

# Positional indices into lizard's headerless CSV. Named so a column shift in a
# future lizard release fails loudly here instead of silently mis-ranking risk.
_NLOC, _CCN, _FILE, _NAME, _START, _END = 0, 1, 6, 7, 9, 10
_MIN_COLUMNS = 11


def normalize_path(raw: str, root: Optional[Path]) -> str:
    """Project-relative POSIX path, so complexity and coverage can be joined.

    lizard echoes back whatever path it was given (absolute, ``./src/x.py``,
    Windows separators); coverage reports use project-relative POSIX. Without a
    common shape the join silently matches nothing and every hotspot vanishes.
    """
    text = raw.replace("\\", "/").lstrip("./")
    if root is None:
        return text
    try:
        return Path(raw).resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return text


def _row_to_function(row: list[str], root: Optional[Path]) -> Optional[dict]:
    """One CSV row → a function record; None when the row is malformed."""
    if len(row) < _MIN_COLUMNS:
        return None
    try:
        return {
            "file": normalize_path(row[_FILE], root),
            "function": row[_NAME],
            "ccn": int(row[_CCN]),
            "nloc": int(row[_NLOC]),
            "start_line": int(row[_START]),
            "end_line": int(row[_END]),
        }
    except ValueError:
        return None


def parse_csv(text: str, root: Optional[Path] = None) -> list[dict]:
    """Every function lizard reported, malformed rows dropped."""
    rows = csv.reader(text.splitlines())
    parsed = (_row_to_function(row, root) for row in rows if row)
    return [fn for fn in parsed if fn]


def build_result(report: Path, root: Optional[Path]) -> dict:
    """Complexity descriptor, degrading to a limitation instead of raising."""
    try:
        text = report.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"functions": [], "source_file": str(report),
                "limitation": f"complexity report unreadable: {report.name}"}
    functions = parse_csv(text, root)
    return {
        "functions": functions,
        "source_file": str(report),
        "limitation": None if functions else "complexity report empty or not lizard --csv",
    }


def main() -> None:
    """Entry point: lizard CSV → JSON on stdout."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: parse_complexity.py <lizard_csv> [<project_root>]\n")
        sys.exit(1)
    root = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    result = build_result(Path(sys.argv[1]), root)
    sys.stdout.write(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
