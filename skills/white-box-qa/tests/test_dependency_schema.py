#!/usr/bin/env python3
"""Self-check do bloco `dependency` opcional no schema (F3.8)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import validate_report_schema as schema  # noqa: E402


def _finding(dep):
    return {"id": "F-1", "severity": "low", "category": "maintainability",
            "file": "package-lock.json", "evidence": "x", "impact": "y",
            "root_cause_hypothesis": "z", "recommendation": "w",
            "false_positive_risk": "low", "status": "open",
            "source": "wbqa-dependency-audit",
            "verification_status": "confirmed", "commands_run": ["c"],
            "finding_type": "informational", "dependency": dep}


def _fields(finding):
    return [v["field"] for v in schema.validate([finding])]


def test_valid_dependency_block_passes():
    dep = {"ecosystem": "npm", "name": "foo", "installed_version": "1.0.0",
           "direct": True, "provenance_tier": "t2-osv-api"}
    assert schema.validate([_finding(dep)]) == []


def test_absent_dependency_is_valid():
    f = _finding({})  # nenhum bloco -> None
    del f["dependency"]
    assert schema.validate([f]) == []


def test_dependency_must_be_object():
    assert "dependency" in _fields(_finding("nope"))


def test_bad_provenance_tier_rejected():
    dep = {"ecosystem": "npm", "name": "foo", "installed_version": "1.0.0",
           "direct": True, "provenance_tier": "made-up"}
    assert "dependency.provenance_tier" in _fields(_finding(dep))


def test_direct_must_be_bool():
    dep = {"ecosystem": "npm", "name": "foo", "installed_version": "1.0.0",
           "direct": "yes", "provenance_tier": "t1-native"}
    assert "dependency.direct" in _fields(_finding(dep))


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
