#!/usr/bin/env python3
"""Self-check dos campos CVSS opcionais no schema (P4).

Sem framework: `python3 tests/test_cvss_schema.py`. Exit 0 = tudo passa.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import validate_report_schema as schema  # noqa: E402


def _finding(**over):
    base = {
        "id": "F-001", "severity": "medium", "category": "security",
        "file": "src/app.py", "line": 42, "evidence": "x = 1",
        "impact": "algo", "root_cause_hypothesis": "y", "recommendation": "z",
        "false_positive_risk": "low", "status": "open", "source": "bandit",
        "verification_status": "partially_verified",
    }
    base.update(over)
    return base


def _viol_fields(finding):
    return [v["field"] for v in schema.validate([finding])]


def test_no_cvss_is_valid():
    assert schema.validate([_finding()]) == []


def test_valid_cvss_passes():
    f = _finding(cvss_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
                 cvss_score=9.8)
    assert schema.validate([f]) == [], schema.validate([f])


def test_cvss_score_out_of_range_rejected():
    assert "cvss_score" in _viol_fields(_finding(cvss_score=12.0))
    assert "cvss_score" in _viol_fields(_finding(cvss_score=-1))


def test_cvss_score_bool_rejected():
    assert "cvss_score" in _viol_fields(_finding(cvss_score=True))


def test_cvss_vector_empty_rejected():
    assert "cvss_vector" in _viol_fields(_finding(cvss_vector=""))
    assert "cvss_vector" in _viol_fields(_finding(cvss_vector="   "))


def test_cvss_score_zero_is_valid():
    assert schema.validate([_finding(cvss_score=0)]) == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
