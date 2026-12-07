#!/usr/bin/env python3
"""Tests for baseline.py: fingerprint-based finding suppression."""

import json
import sys
import tempfile
from pathlib import Path


def _sys_path():
    """Add scripts dir to sys.path."""
    scripts = Path(__file__).parent.parent / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))


def test_baseline_suppress_identical_finding():
    """Test that identical findings are suppressed."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    assert result["new_findings"] == []
    assert result["suppressed"]["count"] == 1
    assert len(result["suppressed"]["fingerprints"]) == 1


def test_baseline_line_offset_survives():
    """Test that findings with different line numbers are still suppressed (fingerprinting ignores line)."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "line": 42,
            "severity": "high",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "line": 15,
            "severity": "high",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    # Should be suppressed because fingerprint ignores line
    assert result["new_findings"] == []
    assert result["suppressed"]["count"] == 1


def test_baseline_new_finding_not_suppressed():
    """Test that truly new findings are not suppressed."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'newsecret456'",
            "severity": "high",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    assert len(result["new_findings"]) == 1
    assert result["new_findings"][0]["id"] == "f1"
    assert result["suppressed"]["count"] == 0


def test_baseline_normalize_whitespace():
    """Test that evidence normalization handles whitespace differences."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "issue",
            "cwe": "000",
            "evidence": "some   code   here",  # Multiple spaces
            "severity": "low",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "issue",
            "cwe": "000",
            "evidence": "some code here",  # Single space
            "severity": "low",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    # Should be suppressed after normalization
    assert result["new_findings"] == []
    assert result["suppressed"]["count"] == 1


def test_baseline_remove_line_offsets():
    """Test that pure digit offsets in evidence are stripped during normalization."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "issue",
            "cwe": "000",
            "evidence": "error at line 42 in function foo",
            "severity": "low",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "issue",
            "cwe": "000",
            "evidence": "error at line 999 in function foo",  # Different line number
            "severity": "low",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    # Should be suppressed because line numbers are stripped
    assert result["new_findings"] == []
    assert result["suppressed"]["count"] == 1


def test_baseline_different_file_not_suppressed():
    """Test that findings in different files are not suppressed."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "other.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    assert len(result["new_findings"]) == 1
    assert result["suppressed"]["count"] == 0


def test_baseline_mixed_new_and_suppressed():
    """Test mix of new and suppressed findings."""
    _sys_path()
    from baseline import suppress_by_baseline

    current = [
        {
            "id": "f1",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        },
        {
            "id": "f2",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "api_key = 'newkey456'",
            "severity": "high",
        },
    ]

    baseline = [
        {
            "id": "f0",
            "file": "app.py",
            "category": "hardcoded_secret",
            "cwe": "798",
            "evidence": "password = 'secret123'",
            "severity": "high",
        }
    ]

    result = suppress_by_baseline(current, baseline)

    assert len(result["new_findings"]) == 1
    assert result["new_findings"][0]["id"] == "f2"
    assert result["suppressed"]["count"] == 1


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
