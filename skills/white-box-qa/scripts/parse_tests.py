#!/usr/bin/env python3
"""Parse a test-results report for White-Box QA v2 (SP-1/PR-3, CA-57).

Supports junit.xml, jest --json, and pytest-json-report formats.
Always exits 0: an unrecognised or absent report is a documented limitation,
not an error (cf. normalize_coverage.py).

Usage:
    python3 parse_tests.py <report_file>
"""

import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Optional


# ── XML safety (shared pattern from _coverage_parsers) ───────────────────────

class _NoEntityTarget(ElementTree.TreeBuilder):
    """Refuse DTD/entity declarations to block XXE."""

    def doctype(self, name: str, pubid: str, system: str) -> None:
        raise ValueError("DTD/DOCTYPE not allowed in test-results report")


def _parse_xml_safe(text: str) -> ElementTree.Element:
    """Parse XML string with entity resolution disabled."""
    parser = ElementTree.XMLParser(target=_NoEntityTarget())
    parser.feed(text)
    return parser.close()


# ── Null result ───────────────────────────────────────────────────────────────

def _empty(limitation: str) -> dict:
    """Return a degraded result with all counters null."""
    return {
        "planned": None, "executed": None, "passed": None,
        "failed": None, "blocked": None,
        "suites": [], "catalog": [], "limitation": limitation,
    }


# ── junit.xml ─────────────────────────────────────────────────────────────────

def _parse_junit(text: str) -> Optional[dict]:
    """Parse a JUnit-compatible XML report.

    Handles both a single <testsuite> root and a <testsuites> wrapper.
    """
    try:
        root = _parse_xml_safe(text)
    except (ElementTree.ParseError, ValueError):
        return None

    suites_el = (
        list(root.iter("testsuite"))
        if root.tag == "testsuites"
        else [root] if root.tag == "testsuite" else []
    )
    if not suites_el:
        return None

    total = failures = errors = skipped = 0
    suites = []
    catalog: list[dict] = []

    for suite in suites_el:
        s_tests = int(suite.get("tests", "0") or 0)
        s_fail = int(suite.get("failures", "0") or 0)
        s_err = int(suite.get("errors", "0") or 0)
        s_skip = int(suite.get("skipped", "0") or 0)
        s_passed = s_tests - s_fail - s_err - s_skip
        total += s_tests
        failures += s_fail + s_err
        skipped += s_skip
        name = suite.get("name", "")
        suites.append({"name": name, "passed": s_passed, "failed": s_fail + s_err, "skipped": s_skip})

        for tc in suite.iter("testcase"):
            status = _junit_tc_status(tc)
            catalog.append({
                "id": f"{name}::{tc.get('classname', '')}.{tc.get('name', '')}",
                "name": tc.get("name", ""),
                "type": "unit",
                "status": status,
                "suite": name,
            })

    executed = total - skipped
    return {
        "planned": total, "executed": executed,
        "passed": executed - failures, "failed": failures, "blocked": skipped,
        "suites": suites, "catalog": catalog, "limitation": None,
    }


def _junit_tc_status(tc: ElementTree.Element) -> str:
    """Derive pass/fail/skipped from a <testcase> element."""
    if tc.find("skipped") is not None:
        return "skipped"
    if tc.find("failure") is not None or tc.find("error") is not None:
        return "failed"
    return "passed"


# ── jest --json ───────────────────────────────────────────────────────────────

def _parse_jest(data: dict) -> Optional[dict]:
    """Parse Jest --json output (numTotalTests / numPassedTests / testResults)."""
    if "numTotalTests" not in data:
        return None
    total = int(data.get("numTotalTests", 0))
    passed = int(data.get("numPassedTests", 0))
    failed = int(data.get("numFailedTests", 0))
    pending = int(data.get("numPendingTests", 0))
    todo = int(data.get("numTodoTests", 0))
    blocked = pending + todo
    executed = total - blocked

    suites = []
    catalog: list[dict] = []
    for suite_data in data.get("testResults", []):
        if not isinstance(suite_data, dict):
            continue
        s_name = suite_data.get("testFilePath", suite_data.get("ancestorTitles", ""))
        s_passed = s_failed = s_skipped = 0
        for tc in suite_data.get("testResults", []) if "testResults" in suite_data else []:
            if not isinstance(tc, dict):
                continue
            status = tc.get("status", "unknown")
            if status == "passed":
                s_passed += 1
            elif status in ("failed", "todo"):
                s_failed += 1
            else:
                s_skipped += 1
            catalog.append({
                "id": f"{s_name}::{tc.get('fullName', tc.get('title', ''))}",
                "name": tc.get("title", ""),
                "type": "unit",
                "status": "passed" if status == "passed" else "failed" if status == "failed" else "skipped",
                "suite": s_name,
            })
        suites.append({"name": s_name, "passed": s_passed, "failed": s_failed, "skipped": s_skipped})

    return {
        "planned": total, "executed": executed,
        "passed": passed, "failed": failed, "blocked": blocked,
        "suites": suites, "catalog": catalog, "limitation": None,
    }


# ── pytest-json-report ────────────────────────────────────────────────────────

def _parse_pytest_json(data: dict) -> Optional[dict]:
    """Parse pytest-json-report output (summary key with passed/failed/etc.)."""
    summary = data.get("summary")
    if not isinstance(summary, dict):
        return None
    total = int(summary.get("total", 0))
    passed = int(summary.get("passed", 0))
    failed = int(summary.get("failed", 0))
    error = int(summary.get("error", 0))
    skipped = int(summary.get("skipped", 0))
    deselected = int(summary.get("deselected", 0))
    blocked = skipped + deselected
    executed = total - blocked

    catalog: list[dict] = []
    for tc in data.get("tests", []):
        if not isinstance(tc, dict):
            continue
        outcome = tc.get("outcome", "unknown")
        catalog.append({
            "id": tc.get("nodeid", ""),
            "name": tc.get("nodeid", ""),
            "type": "unit",
            "status": "passed" if outcome == "passed" else "failed" if outcome in ("failed", "error") else "skipped",
            "suite": tc.get("nodeid", "").split("::")[0],
        })

    suites: dict[str, dict] = {}
    for entry in catalog:
        s = entry["suite"]
        if s not in suites:
            suites[s] = {"name": s, "passed": 0, "failed": 0, "skipped": 0}
        if entry["status"] == "passed":
            suites[s]["passed"] += 1
        elif entry["status"] == "failed":
            suites[s]["failed"] += 1
        else:
            suites[s]["skipped"] += 1

    return {
        "planned": total, "executed": executed,
        "passed": passed, "failed": failed + error, "blocked": blocked,
        "suites": list(suites.values()), "catalog": catalog, "limitation": None,
    }


# ── Dispatch ──────────────────────────────────────────────────────────────────

def parse_report(path: Path) -> dict:
    """Parse a test-results report, degrading cleanly on any failure."""
    if not path.is_file():
        return _empty("test report absent; results not captured")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return _empty("test report unreadable")

    # JUnit XML is identified by the .xml extension and <testsuite> root tag.
    if path.suffix.lower() == ".xml":
        result = _parse_junit(text)
        return result if result is not None else _empty("XML report not a valid JUnit testsuite")

    # JSON dispatch: detect format by key presence.
    try:
        data = json.loads(text)
    except ValueError:
        return _empty("formato não reconhecido")
    if not isinstance(data, dict):
        return _empty("formato não reconhecido")

    for attempt in (_parse_jest, _parse_pytest_json):
        result = attempt(data)
        if result is not None:
            return result

    return _empty("formato não reconhecido")


def main() -> None:
    """Entry point: parse report path, print JSON summary, exit 0."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: parse_tests.py <report_file>\n")
        sys.exit(1)
    result = parse_report(Path(sys.argv[1]))
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
