#!/usr/bin/env python3
"""Per-file coverage detail for White-Box QA (PR-0).

``_coverage_parsers`` collapses every report into project-wide percentages. That
aggregate cannot answer the only question test generation actually needs: **which
lines and branches were never taken**. Every supported format already carries that
detail (Cobertura ``condition-coverage``, lcov ``DA``/``BRDA``, JaCoCo ``mi``/``mb``);
this module keeps it instead of throwing it away.

Data only — parsing, no IO, no CLI. Each ``from_*`` takes an already-parsed
document and returns a list of :func:`file_entry` dicts.

The null contract matters and is load-bearing for every consumer:

- ``missed_lines: None``  → the format carries no per-line data (Istanbul
  json-summary). "We cannot know."
- ``missed_lines: []``    → per-line data exists and every line was covered.
- ``branches_total: None``→ no branch data in this report at all.
- ``branches_total: 0``   → branch data exists; this file has no branches.

Collapsing "unknown" into "zero" would let a hotspot rank as fully covered
because the report simply did not say. Never do it.
"""

from typing import Optional


def file_entry(
    path: str,
    lines_covered: int,
    lines_total: int,
    missed_lines: Optional[list[int]] = None,
    branches_covered: Optional[int] = None,
    branches_total: Optional[int] = None,
    partial_branch_lines: Optional[list[int]] = None,
) -> dict:
    """Build one per-file coverage record with the uniform shape."""
    return {
        "path": path.replace("\\", "/"),
        "lines_covered": lines_covered,
        "lines_total": lines_total,
        "lines_pct": _pct(lines_covered, lines_total),
        "missed_lines": missed_lines,
        "branches_covered": branches_covered,
        "branches_total": branches_total,
        "branches_pct": _pct(branches_covered, branches_total),
        "partial_branch_lines": partial_branch_lines,
    }


def _pct(covered: Optional[int], total: Optional[int]) -> Optional[float]:
    """Percentage, or None when the denominator is unknown or zero."""
    if covered is None or not total:
        return None
    return round(covered / total * 100, 2)


# ── Cobertura / tarpaulin ────────────────────────────────────────────────────

def _condition_ratio(line) -> Optional[tuple[int, int]]:
    """Extract (taken, total) from a Cobertura ``condition-coverage`` attribute.

    The attribute reads ``"50% (1/2)"``. A line without it is not a branch point.
    """
    raw = line.get("condition-coverage")
    if not raw or "(" not in raw:
        return None
    inside = raw.split("(", 1)[1].rstrip(")")
    taken, _, total = inside.partition("/")
    try:
        return int(taken), int(total)
    except ValueError:
        return None


def _accumulate_cobertura_class(acc: dict, klass) -> None:
    """Fold one <class> element into the per-filename accumulator.

    Java Cobertura emits one <class> per class, so several share a filename;
    coverage.py emits one per file. Merging by filename handles both.
    """
    for line in klass.iter("line"):
        number = int(line.get("number", "0"))
        hits = int(line.get("hits", "0"))
        acc["total"] += 1
        if hits > 0:
            acc["covered"] += 1
        else:
            acc["missed"].append(number)
        ratio = _condition_ratio(line)
        if ratio is None:
            continue
        taken, total = ratio
        acc["br_covered"] += taken
        acc["br_total"] += total
        if taken < total:
            acc["partial"].append(number)


def _new_acc() -> dict:
    """Empty per-file accumulator."""
    return {"total": 0, "covered": 0, "missed": [], "br_covered": 0,
            "br_total": 0, "partial": []}


def from_cobertura(root) -> list[dict]:
    """Per-file detail from a parsed Cobertura/tarpaulin document."""
    by_file: dict[str, dict] = {}
    for klass in root.iter("class"):
        filename = klass.get("filename")
        if not filename:
            continue
        _accumulate_cobertura_class(by_file.setdefault(filename, _new_acc()), klass)
    return [_entry_from_acc(name, acc) for name, acc in sorted(by_file.items())]


def _entry_from_acc(path: str, acc: dict) -> dict:
    """Turn an accumulator into a file entry, honoring the null contract."""
    has_branches = acc["br_total"] > 0
    return file_entry(
        path=path,
        lines_covered=acc["covered"],
        lines_total=acc["total"],
        missed_lines=sorted(acc["missed"]),
        branches_covered=acc["br_covered"] if has_branches else None,
        branches_total=acc["br_total"] if has_branches else None,
        partial_branch_lines=sorted(set(acc["partial"])) if has_branches else None,
    )


# ── lcov ─────────────────────────────────────────────────────────────────────

def _lcov_branch(acc: dict, payload: str) -> None:
    """Fold one ``BRDA:<line>,<block>,<branch>,<taken>`` record.

    ``taken`` is ``-`` when the branch was never evaluated at all.
    """
    parts = payload.split(",")
    if len(parts) < 4:
        return
    line_no = int(parts[0])
    acc["br_total"] += 1
    if parts[3] != "-" and int(parts[3]) > 0:
        acc["br_covered"] += 1
    else:
        acc["partial"].append(line_no)


def _lcov_line(acc: dict, payload: str) -> None:
    """Fold one ``DA:<line>,<hits>`` record."""
    number, _, hits = payload.partition(",")
    acc["total"] += 1
    if int(hits or 0) > 0:
        acc["covered"] += 1
    else:
        acc["missed"].append(int(number))


def from_lcov(text: str) -> list[dict]:
    """Per-file detail from raw lcov.info text (SF: … end_of_record blocks)."""
    entries: list[dict] = []
    path: Optional[str] = None
    acc = _new_acc()
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("SF:"):
            path, acc = line[3:], _new_acc()
        elif line.startswith("DA:"):
            _lcov_line(acc, line[3:])
        elif line.startswith("BRDA:"):
            _lcov_branch(acc, line[5:])
        elif line == "end_of_record" and path:
            entries.append(_entry_from_acc(path, acc))
            path, acc = None, _new_acc()
    return entries


# ── JaCoCo ───────────────────────────────────────────────────────────────────

def _jacoco_line(acc: dict, line) -> None:
    """Fold one JaCoCo <line nr= mi= ci= mb= cb=/> element.

    ``ci`` = covered instructions (0 → the line never ran); ``mb``/``cb`` =
    missed/covered branches on that line.
    """
    number = int(line.get("nr", "0"))
    acc["total"] += 1
    if int(line.get("ci", "0")) > 0:
        acc["covered"] += 1
    else:
        acc["missed"].append(number)
    missed_br = int(line.get("mb", "0"))
    covered_br = int(line.get("cb", "0"))
    acc["br_total"] += missed_br + covered_br
    acc["br_covered"] += covered_br
    if missed_br > 0:
        acc["partial"].append(number)


def from_jacoco(root) -> list[dict]:
    """Per-file detail from a parsed jacoco.xml document."""
    entries = []
    for package in root.iter("package"):
        prefix = package.get("name", "")
        for source in package.iter("sourcefile"):
            acc = _new_acc()
            for line in source.iter("line"):
                _jacoco_line(acc, line)
            name = source.get("name", "")
            path = f"{prefix}/{name}" if prefix else name
            entries.append(_entry_from_acc(path, acc))
    return sorted(entries, key=lambda e: e["path"])


# ── Istanbul json-summary ────────────────────────────────────────────────────

def from_istanbul_summary(data: dict) -> list[dict]:
    """Per-file detail from an Istanbul json-summary.

    This format carries per-file totals but **no per-line detail** — so
    ``missed_lines`` is None, never []. A consumer that needs the exact uncovered
    line must ask for a richer report (lcov / coverage-final.json).
    """
    entries = []
    for path, block in data.items():
        if path == "total" or not isinstance(block, dict):
            continue
        lines = block.get("lines") or {}
        branches = block.get("branches") or {}
        if not isinstance(lines, dict):
            continue
        entries.append(file_entry(
            path=path,
            lines_covered=int(lines.get("covered", 0)),
            lines_total=int(lines.get("total", 0)),
            missed_lines=None,
            branches_covered=_maybe_int(branches.get("covered")),
            branches_total=_maybe_int(branches.get("total")),
            partial_branch_lines=None,
        ))
    return sorted(entries, key=lambda e: e["path"])


def _maybe_int(value) -> Optional[int]:
    """Int, or None when the key was absent (unknown ≠ zero)."""
    return int(value) if isinstance(value, (int, float)) else None
