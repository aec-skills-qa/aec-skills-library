#!/usr/bin/env python3
"""Self-check: a F4.1 ausente degrada a avaliação, salvo opt-out explícito.

Sem framework: `python3 tests/test_cloudflare_degradation.py`. Exit 0 = tudo passa.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _report_data as report_data  # noqa: E402
import _report_model as model  # noqa: E402


def _data(*entries) -> dict:
    return {"exec_entries": list(entries)}


def test_sem_entrada_degrada():
    assert model._cloudflare_audit_missing(_data()) is True


def _executed(run_status=None, **extra) -> dict:
    data = _data({"command": "aec-security-audit", "status": "executed"})
    data["cloudflare_run"] = {"run_status": run_status, **extra} if run_status else None
    return data


def test_executada_completa_nao_degrada():
    assert model._cloudflare_audit_missing(_executed("complete")) is False


def test_executada_sem_run_metadata_degrada():
    assert model._cloudflare_audit_missing(_executed()) is True


def test_executada_incompleta_degrada_com_motivo():
    data = _executed("incomplete", incomplete_reason="budget_cannot_fund_reconnaissance_and_reserves")
    reasons = model.assessment_degradation(data)["reasons"]
    assert any("incompleta" in r and "budget_cannot_fund" in r for r in reasons), reasons


def test_collect_preserva_limitation_e_le_run_metadata():
    evidence = Path(tempfile.mkdtemp(prefix="wbqa_cf_")) / "evidence" / "20261207-000000"
    resources = evidence / "chat-session-resources" / "aec-security-audit"
    resources.mkdir(parents=True)
    (resources / "run-metadata.json").write_text(json.dumps({"run_status": "complete"}), encoding="utf-8")
    entries = [{"phase": "F4.1", "command": "aec-security-audit", "status": "executed",
                "limitation": "sem sandbox do SO: F4.1 entrega no máximo needs_validation"}]
    (evidence / "exec_log.jsonl").write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    data = report_data.collect(evidence)
    assert data["exec_entries"][0]["limitation"].startswith("sem sandbox")
    assert data["cloudflare_run"] == {"run_status": "complete"}
    assert any(l.startswith("sem sandbox") for l in data["limitations"]), data["limitations"]


def test_pulada_por_falha_degrada():
    assert model._cloudflare_audit_missing(
        _data({"command": "aec-security-audit", "status": "skipped", "limitation": "sem Task"})) is True


def test_no_cloudflare_explicito_nao_degrada():
    assert model._cloudflare_audit_missing(
        _data({"command": "aec-security-audit", "status": "skipped", "limitation": "--no-cloudflare"})) is False


def test_motivo_aparece_no_banner():
    result = model.assessment_degradation(_data())
    assert any("aec-security-audit" in reason for reason in result["reasons"]), result["reasons"]


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, func in tests:
        func()
        print(f"ok  {name}")
    print(f"{len(tests)} testes passaram")
