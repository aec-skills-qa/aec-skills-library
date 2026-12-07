#!/usr/bin/env python3
"""Detect flaky tests by comparing multiple test-results reports.

A test is flaky if it changes outcome (PASS ↔ FAIL) across runs.
A test that fails consistently is not flaky — it is a broken test.

Usage:
    python3 detect_flaky.py <report1.xml> <report2.xml> <report3.xml> ...

Exit: 0 (always, output-only)

Output: JSON on stdout with flakiness summary per test and rate.
"""

import json
import sys
from pathlib import Path
from typing import Optional

from parse_tests import parse_report


def _outcome(status: str) -> "str | None":
    """Map a parse_tests status to PASS / FAIL, or None when there is no result.

    ``parse_tests`` emits exactly three statuses: ``passed``, ``failed`` (a JUnit
    ``<failure>`` or ``<error>``) and ``skipped``. Only the first two are results.
    """
    if status == "passed":
        return "PASS"
    if status == "failed":
        return "FAIL"
    return None  # skipped / unknown: no result to compare


def detect_flaky_tests(reports: list[dict]) -> dict:
    """Compare test outcomes across runs; return flakiness by test.

    Args:
        reports: List of parsed test report dicts (from parse_report).

    Returns:
        {
          "limitation": str | None,
          "flaky_tests": [
            {
              "test_id": "classname::name",
              "passes": 2,
              "fails": 1,
              "rate": 0.67,
              "outcomes": ["PASS", "FAIL", "PASS"]
            }
          ],
          "total_flaky": int,
          "run_count": int
        }
    """
    if not reports:
        return {"limitation": "no reports provided", "flaky_tests": [], "total_flaky": 0, "run_count": 0}

    if len(reports) < 2:
        return {
            "limitation": "insufficient reports for flakiness detection (need ≥2)",
            "flaky_tests": [],
            "total_flaky": 0,
            "run_count": len(reports)
        }

    # Flatten all tests from all reports, keyed by identity (classname + name)
    test_outcomes: dict[str, list[str]] = {}

    for report in reports:
        tests = report.get("tests") or []
        for test in tests:
            classname = test.get("classname", "")
            name = test.get("name", "")
            outcome = _outcome(test.get("status", "unknown"))
            # A skipped test produced NO result — it is not a pass and it is not a
            # failure. Counting it as FAIL (anything-but-passed) turns a test that is
            # skipped on Windows and runs on Linux into a fake "flaky", which is the
            # one thing this script exists to avoid reporting.
            if outcome is None:
                continue

            test_id = f"{classname}::{name}" if classname else name
            test_outcomes.setdefault(test_id, []).append(outcome)

    # Identify flaky: tests with mixed outcomes
    flaky = []
    for test_id, outcomes in test_outcomes.items():
        # Flaky = at least one PASS and one FAIL
        has_pass = "PASS" in outcomes
        has_fail = "FAIL" in outcomes

        if has_pass and has_fail:
            passes = outcomes.count("PASS")
            fails = outcomes.count("FAIL")
            rate = passes / len(outcomes)

            flaky.append({
                "test_id": test_id,
                "passes": passes,
                "fails": fails,
                "rate": round(rate, 2),
                "outcomes": outcomes
            })

    # Sort by rate (ascending, so most flaky first)
    flaky.sort(key=lambda t: (t["rate"], t["test_id"]))

    return {
        "limitation": None,
        "flaky_tests": flaky,
        "total_flaky": len(flaky),
        "run_count": len(reports)
    }


def main() -> None:
    """Entry point: parse reports, detect flakiness, output JSON."""
    if len(sys.argv) < 2:
        sys.stderr.write("usage: detect_flaky.py <report1.xml> [<report2.xml> ...]\n")
        sys.exit(0)

    reports = []
    for report_path in sys.argv[1:]:
        path = Path(report_path)
        result = parse_report(path)
        reports.append(result)

    flakiness = detect_flaky_tests(reports)
    sys.stdout.write(json.dumps(flakiness, indent=2, ensure_ascii=False) + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
