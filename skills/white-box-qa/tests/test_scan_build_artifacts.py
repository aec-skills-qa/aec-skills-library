#!/usr/bin/env python3
"""Self-check do scan de secrets em pacotes de build (P2).

Sem framework: `python3 tests/test_scan_build_artifacts.py`. Exit 0 = tudo passa.
"""
import sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import scan_build_artifacts as sba          # noqa: E402
import validate_report_schema as schema     # noqa: E402

SECRET = "AKIAIOSFODNN7EXAMPLE"  # AWS-shaped, matches HIGH_RISK_PATTERNS["AWS"]


def _make_pkg(tmp: Path) -> Path:
    pkg = tmp / "App.nupkg"
    with zipfile.ZipFile(pkg, "w") as z:
        z.writestr("lib/appsettings.json", '{"aws_key": "%s"}' % SECRET)
        z.writestr("lib/App.dll", b"\x00\x01MZ binary payload not text")
    return pkg


def test_secret_in_package_is_found(tmp_path_factory=None):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _make_pkg(root)
        findings = sba.scan_project(root)
        assert len(findings) == 1, findings
        f = findings[0]
        assert f["category"] == "security" and f["cwe"] == "CWE-798"
        assert f["sweep_id"] == "S1" and f["source"] == "wbqa-artifact-scan"
        assert "App.nupkg" in f["file"] and "appsettings.json" in f["file"]


def test_binary_entry_is_skipped():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _make_pkg(root)
        findings = sba.scan_project(root)
        assert all(".dll" not in f["file"] for f in findings)


def test_evidence_is_redacted():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _make_pkg(root)
        f = sba.scan_project(root)[0]
        assert SECRET not in f["evidence"], "raw secret leaked into evidence"


def test_findings_await_refutation_but_are_otherwise_valid():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d); _make_pkg(root)
        findings = sba.scan_project(root)
        viols = schema.validate(findings)
        # o único bloqueio é `refutation` — o F4.5 (wbqa-refuter) o preenche depois;
        # o resto do finding já é schema-válido.
        assert viols and all(v["field"] == "refutation" for v in viols), viols


def test_no_packages_no_findings():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        assert sba.scan_project(Path(d)) == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
