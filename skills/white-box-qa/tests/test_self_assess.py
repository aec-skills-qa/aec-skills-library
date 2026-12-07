#!/usr/bin/env python3
"""Self-check for o scorer de auto-avaliação (F7).

Sem framework: `python3 tests/test_self_assess.py`. Exit 0 = tudo passa.

Pontua a QUALIDADE DA EXECUÇÃO do wbqa, não o alvo. Determinístico: mesmos
artefatos → mesmo score. Dimensões N/A renormalizam os pesos, para que uma run
sem --exploit não perca pontos por não ter provado exploit nenhum.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import self_assess as sa  # noqa: E402


def _run_completa() -> dict:
    """Todas as fases executadas, cobertura medida, sem achados graves pendentes."""
    fases = ["F1", "F3", "F3.5", "F3.7", "F3.8", "F3.9", "F4", "F4.4", "F5", "F6"]
    return {
        "coverage_pct": 82.0,
        "exploit_requested": False,
        "exec_entries": [{"phase": f, "command": f, "status": "executed"} for f in fases],
        "findings": [],
        "logic_validation": {"external_oracle": True, "rules_total": 3},
    }


def test_run_completa_pontua_alto():
    assert sa.score(_run_completa()) >= 85, "run completa e limpa tem que pontuar alto"


def test_muitas_fases_puladas_derruba_o_score():
    dados = _run_completa()
    dados["exec_entries"] = [
        {"phase": "F1", "command": "F1", "status": "executed"},
        {"phase": "F3", "command": "F3", "status": "skipped"},
        {"phase": "F4", "command": "F4", "status": "skipped"},
    ]
    assert sa.score(dados) < sa.score(_run_completa()), "pular fases baixa a confiança"


def test_deterministico():
    assert sa.score(_run_completa()) == sa.score(_run_completa())


def test_dimensao_de_exploit_e_NA_sem_flag():
    resultado = sa.assess(_run_completa())
    exploit = next(d for d in resultado["dimensions"] if d["name"] == "validacao_exploit")
    assert exploit["applicable"] is False, "sem --exploit a dimensão não se aplica"


def test_NA_nao_penaliza():
    # A mesma run, uma marcada com --exploit sem validar, outra sem pedir exploit.
    sem_flag = _run_completa()
    pediu_sem_validar = _run_completa()
    pediu_sem_validar["exploit_requested"] = True
    pediu_sem_validar["findings"] = [{"severity": "high", "exploitability": "likely"}]
    assert sa.score(pediu_sem_validar) < sa.score(sem_flag), \
        "pedir exploit e não validar penaliza; não pedir é neutro"


def test_fase_obrigatoria_ausente_conta_como_lacuna():
    # Fase que nunca rodou não deixa linha nenhuma no ledger. Contando só
    # executed-vs-skipped, derrubar a F4.4 SUBIA o score (run 20260721-080923).
    sem_f44 = _run_completa()
    sem_f44["exec_entries"] = [e for e in sem_f44["exec_entries"] if e["phase"] != "F4.4"]
    assert sa.score(sem_f44) < sa.score(_run_completa()), \
        "sumir com uma fase obrigatória não pode melhorar a nota"


def test_integridade_de_evidencia_exige_prova_no_ledger():
    autodeclarado = _run_completa()
    autodeclarado["validator_drops"] = 0  # telemetria sem entrada do validador
    dimensao = next(d for d in sa.assess(autodeclarado)["dimensions"]
                    if d["name"] == "integridade_evidencia")
    assert dimensao["applicable"] is False, \
        "drops autodeclarado sem dispatch no ledger não pode valer nota cheia"


def test_integridade_de_evidencia_conta_com_o_validador_no_ledger():
    comprovado = _run_completa()
    comprovado["validator_drops"] = 0
    comprovado["exec_entries"].append({"phase": "F4.4", "command": "wbqa-evidence-validator",
                                       "status": "executed"})
    dimensao = next(d for d in sa.assess(comprovado)["dimensions"]
                    if d["name"] == "integridade_evidencia")
    assert dimensao["applicable"] is True and dimensao["raw"] == 1.0


def test_learnings_nomeiam_a_lacuna():
    dados = _run_completa()
    dados["coverage_pct"] = None  # cobertura não medida
    learnings = sa.assess(dados)["learnings"]
    assert any(l["dimensao"] == "cobertura" for l in learnings), \
        "uma dimensão fraca vira aprendizado nomeado"


def _oraculo(dados: dict) -> dict:
    return next(d for d in sa.assess(dados)["dimensions"] if d["name"] == "oraculo_regras")


def test_oraculo_externo_pontua_cheio():
    assert _oraculo(_run_completa()) == {"name": "oraculo_regras", "applicable": True, "raw": 1.0, "weight": 10}


def test_so_regras_internas_pontua_metade_e_sem_regras_zero():
    so_internas = dict(_run_completa(), logic_validation={"external_oracle": False, "rules_total": 2})
    assert _oraculo(so_internas)["raw"] == 0.5
    vazio = dict(_run_completa(), logic_validation={"external_oracle": False, "rules_total": 0})
    assert _oraculo(vazio)["raw"] == 0.0
    assert sa.score(vazio) < sa.score(_run_completa()), "sem oráculo a confiança cai"


def test_oraculo_nao_se_aplica_sem_f39_no_ledger():
    dados = _run_completa()
    dados["exec_entries"] = [e for e in dados["exec_entries"] if e["phase"] != "F3.9"]
    assert _oraculo(dados)["applicable"] is False


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} checks, todos passaram")
