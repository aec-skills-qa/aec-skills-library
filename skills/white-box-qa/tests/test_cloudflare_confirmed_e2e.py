#!/usr/bin/env python3
"""Ponta a ponta do caminho `confirmed` da F4.1.

Sem framework: `python3 tests/test_cloudflare_confirmed_e2e.py`. Exit 0 = tudo passa.

Numa avaliação real a F4.1 devolveu 0 achados nos dois repos, então nenhum achado
real passou por validador -> adaptador -> write_findings -> gate literal. Este teste
faz esse caminho com um `findings.json` no formato da skill (SQL injection).
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
FIXTURE = HERE / "fixtures" / "cloudflare_confirmed"
VALIDATOR = HERE.parent.parent / "aec-security-audit" / "validate-findings.cjs"
sys.path.insert(0, str(SCRIPTS))
import cloudflare_findings_adapter as adapter  # noqa: E402
import verify_evidence_literal as literal  # noqa: E402


def _workspace() -> tuple:
    base = Path(tempfile.mkdtemp(prefix="wbqa_cf_e2e_"))
    project = base / "projeto"
    shutil.copytree(FIXTURE / "project", project)
    evidence = base / "evidence" / "20261207-120000"
    evidence.mkdir(parents=True)
    (evidence / "metadata.json").write_text(json.dumps({"project_path": str(project)}), encoding="utf-8")
    return base, project, evidence


def test_confirmed_atravessa_validador_adaptador_e_gates():
    if shutil.which("node") is None:
        print("skip: node ausente")
        return
    base, project, evidence = _workspace()
    cf_findings = FIXTURE / "findings.json"
    validated = subprocess.run(["node", str(VALIDATOR), str(cf_findings)], capture_output=True, text=True)
    assert validated.returncode == 0, validated.stdout + validated.stderr

    records = json.loads(cf_findings.read_text(encoding="utf-8"))
    findings, summary = adapter.adapt(records, project)
    assert summary["confirmed"] == 1 and not summary["skipped"], summary
    assert findings[0]["severity"] == "medium" and findings[0]["verification_status"] == "confirmed"

    payload = base / "payload.json"
    payload.write_text(json.dumps({"findings": findings}), encoding="utf-8")
    written = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPTS / "write_findings.py"), str(evidence),
         "--content-file", str(payload), "--reviewer", "security-auditor"],
        capture_output=True, text=True)
    assert written.returncode == 0, written.stdout + written.stderr

    stored = json.loads((evidence / "findings.json").read_text(encoding="utf-8"))["findings"]
    assert literal.integrity_failures(stored, project) == []


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")
