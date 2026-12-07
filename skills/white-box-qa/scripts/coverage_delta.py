#!/usr/bin/env python3
"""Prove the generated tests were worth writing (PR-6, F3.6).

Without this, "we generated 6 tests" is a claim about *activity*. With it, the report
says "coverage of the payment module went from 52% to 84%, and these 11 lines that
had never executed now do" — a claim about *outcome*, backed by two measurements.

Both inputs are ordinary ``coverage.json`` files (PR-0), taken before and after the
generated tests were added. The comparison is per-file, and it is honest about the
directions it cannot see:

- A file present in ``after`` but absent from ``before`` is **newly reached** — some
  test now imports code that nothing imported before. That is the strongest possible
  result and it is reported separately, not folded into an average.
- A file whose ``missed_lines`` is ``null`` in either report cannot be diffed at the
  line level. We say so (``line_delta: null``) rather than inventing a number.
- **A drop in coverage is reported, not hidden.** If a generated test somehow reduced
  coverage, the reader must see it.

Usage:
    python3 coverage_delta.py <before.json> <after.json>
"""

import json
import sys
from pathlib import Path
from typing import Optional


def _by_path(coverage: dict) -> dict[str, dict]:
    return {f["path"]: f for f in (coverage.get("files") or []) if f.get("path")}


def _delta(before: Optional[float], after: Optional[float]) -> Optional[float]:
    """after − before, or None when either side is unknown."""
    if before is None or after is None:
        return None
    return round(after - before, 2)


def _newly_covered(before: dict, after: dict) -> Optional[list[int]]:
    """Lines that were missed before and are executed now. None when undiffable."""
    was = before.get("missed_lines")
    now = after.get("missed_lines")
    if was is None or now is None:
        return None
    return sorted(set(was) - set(now))


def _regressed(before: dict, after: dict) -> Optional[list[int]]:
    """Lines that used to run and no longer do. Should be empty — but we look."""
    was = before.get("missed_lines")
    now = after.get("missed_lines")
    if was is None or now is None:
        return None
    return sorted(set(now) - set(was))


def build_delta(before: dict, after: dict) -> dict:
    """Per-file coverage movement, plus the files no test reached before."""
    before_files, after_files = _by_path(before), _by_path(after)
    changed, newly_reached = [], []
    for path, after_entry in sorted(after_files.items()):
        before_entry = before_files.get(path)
        if before_entry is None:
            newly_reached.append({"path": path, "lines_pct": after_entry.get("lines_pct")})
            continue
        gained = _newly_covered(before_entry, after_entry)
        lost = _regressed(before_entry, after_entry)
        pct_delta = _delta(before_entry.get("lines_pct"), after_entry.get("lines_pct"))
        if not gained and not lost and not pct_delta:
            continue
        changed.append({
            "path": path,
            "before_pct": before_entry.get("lines_pct"),
            "after_pct": after_entry.get("lines_pct"),
            "pct_delta": pct_delta,
            "lines_newly_covered": gained,
            "lines_regressed": lost,
        })
    return {
        "global_before_pct": before.get("coverage_pct"),
        "global_after_pct": after.get("coverage_pct"),
        "global_delta": _delta(before.get("coverage_pct"), after.get("coverage_pct")),
        "files_changed": changed,
        "files_newly_reached": newly_reached,
        "lines_newly_covered_total": sum(
            len(c["lines_newly_covered"] or []) for c in changed),
        "regressions": [c for c in changed if c["lines_regressed"]],
    }


def _load(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: cannot read {path}: {exc}\n")
        sys.exit(1)


def main() -> None:
    """Entry point: two coverage.json files in, the delta out."""
    if len(sys.argv) < 3:
        sys.stderr.write("usage: coverage_delta.py <before.json> <after.json>\n")
        sys.exit(1)
    delta = build_delta(_load(sys.argv[1]), _load(sys.argv[2]))
    sys.stdout.write(json.dumps(delta, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
