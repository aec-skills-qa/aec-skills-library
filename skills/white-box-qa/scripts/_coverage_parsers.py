#!/usr/bin/env python3
"""Coverage report parsers + hardening tables for White-Box QA v1.

Static tables and per-format parsers extracted from ``normalize_coverage``;
that module keeps report discovery, the descriptor shape and the CLI. Kept in a
sibling module so the orchestration stays under the file-size budget without
changing behavior.
"""

import json
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Optional

import _coverage_detail as detail


class _NoEntityTarget(ElementTree.TreeBuilder):
    """Refuse DTD/entity declarations to block XXE + billion-laughs.

    Disabling DOCTYPE on the stdlib parser avoids the defusedxml dependency,
    which is not guaranteed in the target environment and must not be installed.
    """

    def doctype(self, name: str, pubid: str, system: str) -> None:
        raise ValueError("DTD/DOCTYPE not allowed in coverage report")


def _parse_xml_safe(path: Path) -> ElementTree.Element:
    """Parse XML at path with entity resolution disabled."""
    parser = ElementTree.XMLParser(target=_NoEntityTarget())
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    return parser.close()


# stack -> coverage report filenames searched in the project root
_JS = ["lcov.info", "coverage-summary.json"]
COVERAGE_FILES: dict[str, list[str]] = {
    "python": ["coverage.xml", ".coverage"], "nodejs": _JS, "typescript": _JS,
    "go": ["cover.out"], "java": ["jacoco.xml"],
    "ruby": ["coverage/.resultset.json"], "rust": ["tarpaulin-report.xml"],
    "dotnet": ["coverage.cobertura.xml"],
}


# report filenames worth searching for nested under coverage/ (e.g. Angular
# emits coverage/<project>/lcov.info). Restricted to coverage/ on purpose —
# never scan the whole project root.
_NESTED_GLOB_NAMES = {"lcov.info", "coverage-summary.json"}


def _find_nested(project_root: Path, names: list[str]) -> Optional[Path]:
    """Search coverage/**/ for the first matching report (deterministic)."""
    for name in names:
        if name not in _NESTED_GLOB_NAMES:
            continue
        matches = sorted(project_root.glob(f"coverage/**/{name}"))
        if matches:
            return matches[0]
    return None


def _pct(covered: int, total: int) -> Optional[dict[str, float]]:
    """Build the per-format result dict, or None if no lines were counted."""
    if total == 0:
        return None
    return {
        "coverage_pct": round(covered / total * 100, 2),
        "lines_covered": covered,
        "lines_total": total,
    }


def _from_cobertura(path: Path) -> Optional[dict]:
    """Parse a Cobertura/coverage.xml report (line-rate, branch-rate, functions)."""
    try:
        root = _parse_xml_safe(path)
    except (ElementTree.ParseError, OSError, ValueError):
        return None
    rate = root.get("line-rate")
    if rate is None:
        return None
    br_rate = root.get("branch-rate")
    branches_pct = round(float(br_rate) * 100, 2) if br_rate is not None else None
    # Cobertura XML does not carry a top-level function counter; derive from
    # <method> elements when present (best-effort).
    methods = list(root.iter("method"))
    fn_found = len(methods)
    fn_hit = sum(1 for m in methods if float(m.get("line-rate", "0")) > 0)
    return {
        "coverage_pct": round(float(rate) * 100, 2),
        "lines_covered": int(root.get("lines-covered") or 0),
        "lines_total": int(root.get("lines-valid") or 0),
        "branches_pct": branches_pct,
        "functions_pct": _functions_pct(fn_hit, fn_found),
        "files": detail.from_cobertura(root),
    }


def _branches_pct(br_covered: int, br_total: int) -> Optional[float]:
    """Compute branch coverage percentage, or None when no branches counted."""
    if br_total == 0:
        return None
    return round(br_covered / br_total * 100, 2)


def _functions_pct(fn_hit: int, fn_found: int) -> Optional[float]:
    """Compute function coverage percentage, or None when no functions counted."""
    if fn_found == 0:
        return None
    return round(fn_hit / fn_found * 100, 2)


def _from_lcov(path: Path) -> Optional[dict]:
    """Parse an lcov.info report (LF/LH for lines; BRDA/BRF/BRH for branches; FNF/FNH for functions)."""
    total = covered = 0
    br_found = br_hit = 0
    fn_found = fn_hit = 0
    text = path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        if line.startswith("LF:"):
            total += int(line[3:] or 0)
        elif line.startswith("LH:"):
            covered += int(line[3:] or 0)
        elif line.startswith("BRF:"):
            br_found += int(line[4:] or 0)
        elif line.startswith("BRH:"):
            br_hit += int(line[4:] or 0)
        elif line.startswith("FNF:"):
            fn_found += int(line[4:] or 0)
        elif line.startswith("FNH:"):
            fn_hit += int(line[4:] or 0)
    base = _pct(covered, total)
    if base is None:
        return None
    base["branches_pct"] = _branches_pct(br_hit, br_found)
    base["functions_pct"] = _functions_pct(fn_hit, fn_found)
    base["files"] = detail.from_lcov(text)
    return base


def _from_jacoco(path: Path) -> Optional[dict]:
    """Parse a jacoco.xml report (LINE counter, missed/covered)."""
    try:
        root = _parse_xml_safe(path)
    except (ElementTree.ParseError, OSError, ValueError):
        return None
    for counter in root.iter("counter"):
        if counter.get("type") == "LINE":
            missed = int(counter.get("missed", "0"))
            covered = int(counter.get("covered", "0"))
            base = _pct(covered, missed + covered)
            if base is None:
                return None
            base["files"] = detail.from_jacoco(root)
            return base
    return None


def _from_json_summary(path: Path) -> Optional[dict]:
    """Parse an Istanbul json-summary (total.lines); None if the shape is absent.

    Preferred machine-readable Angular/Karma output over the fragile HTML report.
    Carries per-file totals but no per-line detail — see ``_coverage_detail``.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (ValueError, OSError):
        return None
    lines = data.get("total", {}).get("lines") if isinstance(data, dict) else None
    if not isinstance(lines, dict):
        return None
    base = _pct(int(lines.get("covered", 0)), int(lines.get("total", 0)))
    if base is None:
        return None
    base["files"] = detail.from_istanbul_summary(data)
    return base


# filename -> parser (tarpaulin shares the Cobertura line-rate attribute)
_PARSERS = {
    "coverage.xml": _from_cobertura,
    "tarpaulin-report.xml": _from_cobertura,
    "coverage.cobertura.xml": _from_cobertura,
    "lcov.info": _from_lcov,
    "coverage-summary.json": _from_json_summary,
    "jacoco.xml": _from_jacoco,
}


def _extract(report: Path) -> Optional[dict[str, float]]:
    """Dispatch extraction based on the report filename."""
    parser = _PARSERS.get(report.name)
    return parser(report) if parser else None
