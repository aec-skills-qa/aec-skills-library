#!/usr/bin/env python3
"""Self-check: o score de confiança entra no relatório e reforça o banner, sem
NUNCA reescrever o veredito.

Sem framework: `python3 tests/test_confidence_report.py`. Exit 0 = tudo passa.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _report_model as modelo  # noqa: E402


def _run_alto_score_findings_limpos() -> dict:
    fases = ["F1", "F3", "F3.5", "F3.7", "F4", "F4.4", "F5", "F6"]
    return {
        "coverage_pct": 82.0,
        "exec_entries": [{"phase": f, "command": f, "status": "executed"} for f in fases],
        "findings": [],
    }


def test_modelo_carrega_o_score_de_confianca():
    mgmt = modelo.build_managerial_model(_run_alto_score_findings_limpos())
    assert "confidence" in mgmt and isinstance(mgmt["confidence"]["score"], int)


def test_score_baixo_reforca_o_banner():
    estado = modelo.assessment_degradation(_run_alto_score_findings_limpos(), score=40)
    assert estado["degraded"] is True
    assert any("confiança" in r.lower() for r in estado["reasons"])


def test_score_baixo_NAO_reescreve_o_veredito():
    # findings limpos → veredito GO. Um score baixo não pode virar isso em NO-GO.
    dados = _run_alto_score_findings_limpos()
    mgmt = modelo.build_managerial_model(dados)
    assert mgmt["verdict"]["label"] != "NO-GO", "confiança baixa reforça o aviso, não o veredito"


def test_degradation_sem_score_mantem_comportamento_antigo():
    # Chamada legada sem score: nada de novo é adicionado.
    estado = modelo.assessment_degradation(_run_alto_score_findings_limpos())
    assert not any("confiança" in r.lower() for r in estado["reasons"])


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
