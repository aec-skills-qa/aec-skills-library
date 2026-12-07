#!/usr/bin/env python3
"""Self-check do adaptador aec-security-audit -> payload da F4.

Sem framework: `python3 tests/test_cloudflare_findings_adapter.py`. Exit 0 = tudo passa.
O teste que mais importa: o achado adaptado passa no schema e no gate de evidência
literal da F4 — um adaptador que gera payload rejeitado quebraria a F4 em campo.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cloudflare_findings_adapter as adapter  # noqa: E402
import validate_report_schema as schema  # noqa: E402
import verify_evidence_literal as literal  # noqa: E402

SOURCE_LINE = 'db.query("SELECT * FROM users WHERE id=" + req.params.id)'


def _trace(file="src/api.js", line=2):
    return [{"kind": "entrypoint", "file": file, "line": 1, "scope": "handler", "description": "entrada"},
            {"kind": "sink", "file": file, "line": line, "scope": "handler", "description": "sink"}]


def _confirmed(severity="medium", **over):
    record = {
        "verdict": "confirmed", "fingerprint": "sqli-users", "title": "SQL injection",
        "description": "d", "root_cause": "concatenação", "intended_behavior": "parametrizar",
        "trace": _trace(), "evidence": [{"file": "src/api.js", "line": 2, "description": "e"}],
        "conditions": [],
        "execution": {"attacker_perspective": "anon", "payloads": ["1 OR 1=1"],
                      "instructions": ["GET /u/1 OR 1=1", "observar todas as linhas"],
                      "observed_result": "retornou todos os usuários"},
        "remediation": {"strategy": "usar query parametrizada"},
        "severity": {"likelihood": {"score": "high", "reason": "r"},
                     "impact": {"score": "high", "reason": "vaza dados"}, "overall_severity": severity},
        "confidence": {"score": "high", "reason": "reproduzido"},
    }
    record.update(over)
    return record


def _pending():
    return {"verdict": "needs_validation", "fingerprint": "ssrf-maybe", "title": "SSRF?",
            "description": "talvez", "claimed_root_cause": "url livre", "trace": _trace(),
            "evidence": [{"file": "src/api.js", "line": 2, "description": "e"}],
            "blockers": ["falta ambiente"], "validation_plan": {"local": "subir o serviço"}}


def _rejected():
    return {"verdict": "rejected", "fingerprint": "xss-no", "title": "x", "description": "x",
            "claimed_root_cause": "x", "trace": _trace(), "evidence": [], "reason": "sanitizado"}


def _project(root: Path) -> Path:
    (root / "src").mkdir()
    (root / "src" / "api.js").write_text(f"function h(req) {{\n  {SOURCE_LINE}\n}}\n", encoding="utf-8")
    return root


def test_confirmed_passes_schema_and_literal_gate():
    with tempfile.TemporaryDirectory() as tmp:
        root = _project(Path(tmp))
        findings, summary = adapter.adapt([_confirmed()], root)
        assert summary["confirmed"] == 1, summary
        assert schema._check_finding(findings[0]) == [], schema._check_finding(findings[0])
        assert literal.integrity_failures(findings, root) == []
        assert findings[0]["source"] == "security-auditor"


def test_informational_severity_is_mapped_to_info():
    with tempfile.TemporaryDirectory() as tmp:
        findings, _ = adapter.adapt([_confirmed("informational")], _project(Path(tmp)))
        assert findings[0]["severity"] == "info"


def test_high_confirmed_only_lacks_refutation():
    with tempfile.TemporaryDirectory() as tmp:
        findings, _ = adapter.adapt([_confirmed("high")], _project(Path(tmp)))
        fields = {v["field"] for v in schema._check_finding(findings[0])}
        assert fields == {"refutation"}, fields


def test_needs_validation_becomes_unverified_info():
    with tempfile.TemporaryDirectory() as tmp:
        root = _project(Path(tmp))
        findings, summary = adapter.adapt([_pending()], root)
        assert summary["needs_validation"] == 1
        assert findings[0]["severity"] == "info" and findings[0]["verification_status"] == "unverified"
        assert schema._check_finding(findings[0]) == []


def test_rejected_is_dropped():
    with tempfile.TemporaryDirectory() as tmp:
        findings, summary = adapter.adapt([_rejected()], _project(Path(tmp)))
        assert findings == [] and summary["rejected"] == 1


def test_path_escaping_root_is_skipped_not_read():
    with tempfile.TemporaryDirectory() as tmp:
        root = _project(Path(tmp))
        record = _confirmed(trace=_trace(file="../outside.txt"))
        findings, summary = adapter.adapt([record], root)
        assert findings == [] and len(summary["skipped"]) == 1, summary


def test_line_beyond_file_is_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        findings, summary = adapter.adapt([_confirmed(trace=_trace(line=99))], _project(Path(tmp)))
        assert findings == [] and "fora do arquivo" in summary["skipped"][0]["reason"]


def test_malformed_record_is_skipped_with_reason_not_a_crash():
    with tempfile.TemporaryDirectory() as tmp:
        broken = {"verdict": "confirmed", "fingerprint": "broken", "trace": _trace()}
        findings, summary = adapter.adapt([broken, _confirmed()], _project(Path(tmp)))
        assert len(findings) == 1 and summary["skipped"][0]["fingerprint"] == "broken", summary
        assert "KeyError" in summary["skipped"][0]["reason"]


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")
